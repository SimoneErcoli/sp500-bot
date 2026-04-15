from __future__ import annotations

import argparse
import json
import os
import time
import threading
import webbrowser
from datetime import datetime
from pathlib import Path
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from sp500_bot.broker import AlpacaBroker, PaperBroker
from sp500_bot.config import BotConfig
from sp500_bot.data import AlphaVantageDailyFeed, CsvDailyBarFeed, MarketDataFeed, SyntheticTrendFeed
from sp500_bot.dashboard import write_backtest_dashboard, write_paper_dashboard
from sp500_bot.engine import BacktestEngine, evaluate_last_signal
from sp500_bot.scheduler import DaemonSchedule, next_run_after, parse_daily_times, schedule_description


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Bot trend-following su SPY/SPX con paper trading.")
    parser.add_argument("--config", help="Percorso a un file JSON di configurazione.")
    parser.add_argument("--symbol", help="Ticker da usare. Default: SPY.")
    parser.add_argument("--data-source", choices=["synthetic", "csv", "alpha_vantage"])
    parser.add_argument("--data-path", help="CSV da usare quando data-source=csv.")
    parser.add_argument("--broker", choices=["paper", "alpaca-paper", "alpaca-live"])
    parser.add_argument("--initial-cash", type=float)
    parser.add_argument("--state-path")
    parser.add_argument("--dashboard-path")
    parser.add_argument("--fee-bps", type=float)
    parser.add_argument("--allow-short", action="store_true")
    parser.add_argument("--allow-live-trading", action="store_true")
    parser.add_argument("--alpha-outputsize", choices=["compact", "full"])

    subparsers = parser.add_subparsers(dest="command", required=True)

    backtest_parser = subparsers.add_parser("backtest", help="Esegue un backtest sui dati disponibili.")
    backtest_parser.add_argument("--save-dashboard", action="store_true", help="Salva anche una dashboard HTML.")
    subparsers.add_parser("run-once", help="Valuta il segnale e aggiorna il paper broker locale.")
    dashboard_parser = subparsers.add_parser("dashboard", help="Genera una dashboard HTML performance.")
    dashboard_parser.add_argument("--mode", choices=["auto", "paper", "backtest"], default="auto")
    dashboard_parser.add_argument("--output", help="Percorso HTML di destinazione.")
    dashboard_parser.add_argument("--refresh-seconds", type=int, default=0, help="Aggiunge auto-refresh HTML ogni N secondi.")

    serve_parser = subparsers.add_parser("serve-dashboard", help="Serve la dashboard via HTTP locale con refresh automatico.")
    serve_parser.add_argument("--mode", choices=["auto", "paper", "backtest"], default="auto")
    serve_parser.add_argument("--output", help="Percorso HTML usato come cache locale.")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8000)
    serve_parser.add_argument("--refresh-seconds", type=int, default=15, help="Auto-refresh del browser e rigenerazione dashboard.")

    daemon_parser = subparsers.add_parser(
        "run-daemon",
        help="Esegue run-once a intervalli o orari fissi e aggiorna la dashboard.",
    )
    daemon_parser.add_argument(
        "--schedule-mode",
        choices=["market-close", "daily", "interval"],
        default="market-close",
        help="market-close usa la chiusura USA, daily usa orari locali, interval usa secondi fissi.",
    )
    daemon_parser.add_argument(
        "--daily-at",
        action="append",
        help="Orario locale HH:MM. Ripetibile o separabile con virgole. Default daily: 22:10.",
    )
    daemon_parser.add_argument(
        "--interval-seconds",
        type=int,
        help="Esegue un ciclo ogni N secondi quando schedule-mode=interval.",
    )
    daemon_parser.add_argument(
        "--after-close-minutes",
        type=int,
        default=10,
        help="Minuti dopo la chiusura USA quando schedule-mode=market-close.",
    )
    daemon_parser.add_argument(
        "--poll-seconds",
        type=int,
        default=20,
        help="Massimo tempo di sleep tra un controllo e il successivo.",
    )
    daemon_parser.add_argument("--run-immediately", action="store_true", help="Esegue subito un primo ciclo.")
    daemon_parser.add_argument("--max-runs", type=int, help="Ferma il daemon dopo N cicli.")
    daemon_parser.add_argument("--run-weekends", action="store_true", help="Non salta sabato e domenica.")
    daemon_parser.add_argument(
        "--ignore-market-holidays",
        action="store_true",
        help="Non salta le festivita NYSE nel calcolo dello scheduler.",
    )
    daemon_parser.add_argument(
        "--dashboard-mode",
        choices=["off", "auto", "paper", "backtest"],
        default="auto",
        help="Aggiorna la dashboard dopo ogni ciclo. Usa off per disabilitare.",
    )
    daemon_parser.add_argument("--dashboard-output", help="Percorso HTML da aggiornare dopo ogni ciclo.")
    daemon_parser.add_argument(
        "--dashboard-refresh-seconds",
        type=int,
        default=15,
        help="Meta refresh inserito nella dashboard aggiornata dal daemon.",
    )
    daemon_parser.add_argument("--stop-on-error", action="store_true", help="Ferma il daemon al primo errore.")

    open_parser = subparsers.add_parser(
        "open-dashboard",
        help="Avvia il server dashboard locale e apre automaticamente il browser.",
    )
    open_parser.add_argument("--mode", choices=["auto", "paper", "backtest"], default="auto")
    open_parser.add_argument("--output", help="Percorso HTML usato come cache locale.")
    open_parser.add_argument("--host", default="127.0.0.1")
    open_parser.add_argument("--port", type=int, default=8000)
    open_parser.add_argument(
        "--refresh-seconds",
        type=int,
        default=15,
        help="Auto-refresh del browser e rigenerazione dashboard.",
    )
    open_parser.add_argument(
        "--open-delay-seconds",
        type=float,
        default=0.35,
        help="Attesa breve prima di aprire il browser.",
    )

    download_parser = subparsers.add_parser("download", help="Scarica dati giornalieri da Alpha Vantage in CSV.")
    download_parser.add_argument("--output", required=True, help="File CSV di destinazione.")

    return parser


def load_config(args: argparse.Namespace) -> BotConfig:
    config = BotConfig.from_file(args.config) if args.config else BotConfig()
    if args.symbol:
        config.symbol = args.symbol
    if args.data_source:
        config.data_source = args.data_source
    if args.data_path:
        config.data_path = args.data_path
    if args.broker:
        config.broker = args.broker
    if args.initial_cash is not None:
        config.initial_cash = args.initial_cash
    if args.state_path:
        config.state_path = args.state_path
    if args.dashboard_path:
        config.dashboard_path = args.dashboard_path
    if args.fee_bps is not None:
        config.fee_bps = args.fee_bps
    if args.alpha_outputsize:
        config.alpha_vantage_outputsize = args.alpha_outputsize
    if args.allow_short:
        config.strategy.allow_short = True
    if args.allow_live_trading:
        config.allow_live_trading = True
    return config


def build_feed(config: BotConfig) -> MarketDataFeed:
    if config.data_source == "synthetic":
        return SyntheticTrendFeed()
    if config.data_source == "csv":
        if not config.data_path:
            raise RuntimeError("Devi specificare --data-path quando data-source=csv.")
        return CsvDailyBarFeed(config.data_path)
    if config.data_source == "alpha_vantage":
        api_key = os.getenv(config.alpha_vantage_api_key_env)
        if not api_key:
            raise RuntimeError(
                f"Variabile ambiente {config.alpha_vantage_api_key_env} non impostata."
            )
        return AlphaVantageDailyFeed(api_key=api_key, outputsize=config.alpha_vantage_outputsize)
    raise RuntimeError(f"Data source non supportato: {config.data_source}")


def run_backtest(
    config: BotConfig,
    save_dashboard: bool = False,
    output_path: str | None = None,
    refresh_seconds: int = 0,
) -> int:
    feed = build_feed(config)
    bars = feed.get_bars(config.symbol)
    report = BacktestEngine(config).run(bars)

    last_trade = report.trades[-1] if report.trades else None
    print(f"Simbolo: {report.symbol}")
    print(f"Capitale iniziale: {report.starting_cash:,.2f}")
    print(f"Capitale finale: {report.ending_equity:,.2f}")
    print(f"Rendimento totale: {report.total_return_pct:.2f}%")
    print(f"Max drawdown: {report.max_drawdown_pct:.2f}%")
    print(f"Numero trade: {report.trade_count}")
    if last_trade:
        print(
            "Ultimo trade: "
            f"{last_trade.side.value} {last_trade.quantity} @ {last_trade.price:.2f} "
            f"({last_trade.timestamp.date().isoformat()})"
        )
    if save_dashboard:
        destination = write_backtest_dashboard(
            report,
            config=config,
            output_path=output_path or config.dashboard_path,
        )
        print(f"Dashboard salvata: {destination}")
    return 0


def run_once(config: BotConfig) -> int:
    feed = build_feed(config)
    bars = feed.get_bars(config.symbol)
    last_bar = bars[-1]

    if config.broker == "paper":
        broker = PaperBroker.load(
            path=config.state_path,
            symbol=config.symbol,
            initial_cash=config.initial_cash,
            fee_bps=config.fee_bps,
        )
        state = broker.account_state(last_bar.close)
        strategy_decision, risk_decision, risk_manager = evaluate_last_signal(
            config,
            bars,
            position=state.position,
            current_equity=state.equity,
            peak_equity=broker.peak_equity,
            risk_state=broker.risk_state,
        )
        trade = broker.rebalance_to_target(
            target_exposure=risk_decision.target_exposure,
            price=last_bar.close,
            timestamp=last_bar.timestamp,
            rebalance_threshold=config.risk.rebalance_threshold,
        )
        risk_manager.sync_position(broker.position, trade.price if trade else last_bar.close)
        broker.risk_state = risk_manager.state
        snapshot = broker.capture_snapshot(
            timestamp=last_bar.timestamp,
            last_price=last_bar.close,
            history_limit=config.snapshot_history_limit,
        )
        broker.save(config.state_path)

        print(f"Timestamp: {last_bar.timestamp.isoformat()}")
        print(f"Segnale strategia: {strategy_decision.reason}")
        print(f"Target exposure: {risk_decision.target_exposure:.2f}")
        if strategy_decision.annualized_volatility is not None:
            print(f"Volatilita annualizzata: {strategy_decision.annualized_volatility:.2%}")
        print(f"Prezzo ultimo close: {last_bar.close:.2f}")
        print(f"Equity paper: {snapshot.equity:,.2f}")
        print(f"Cash paper: {snapshot.cash:,.2f}")
        print(f"Posizione: {snapshot.position_qty} {config.symbol}")
        if trade:
            print(f"Trade eseguito: {trade.side.value} {trade.quantity} @ {trade.price:.2f}")
        else:
            print("Trade eseguito: nessuno")
        return 0

    if config.broker in {"alpaca-paper", "alpaca-live"}:
        api_key = os.getenv(config.alpaca_api_key_env)
        api_secret = os.getenv(config.alpaca_api_secret_env)
        if not api_key or not api_secret:
            raise RuntimeError(
                f"Variabili ambiente {config.alpaca_api_key_env} e {config.alpaca_api_secret_env} richieste."
            )

        mode = "paper" if config.broker == "alpaca-paper" else "live"
        broker = AlpacaBroker(
            api_key=api_key,
            api_secret=api_secret,
            mode=mode,
            allow_live_trading=config.allow_live_trading,
        )
        state = broker.account_state(config.symbol)
        strategy_decision, risk_decision, _ = evaluate_last_signal(
            config,
            bars,
            position=state.position,
            current_equity=state.equity,
            peak_equity=state.equity,
        )
        order = broker.rebalance_to_target(
            symbol=config.symbol,
            target_exposure=risk_decision.target_exposure,
            last_price=last_bar.close,
            rebalance_threshold=config.risk.rebalance_threshold,
        )
        print(f"Timestamp: {last_bar.timestamp.isoformat()}")
        print(f"Segnale strategia: {strategy_decision.reason}")
        print(f"Target exposure: {risk_decision.target_exposure:.2f}")
        if strategy_decision.annualized_volatility is not None:
            print(f"Volatilita annualizzata: {strategy_decision.annualized_volatility:.2%}")
        print(f"Prezzo ultimo close: {last_bar.close:.2f}")
        print(f"Ordine Alpaca: {json.dumps(order, indent=2) if order else 'nessun ordine'}")
        return 0

    raise RuntimeError(f"Broker non supportato: {config.broker}")


def download_data(config: BotConfig, output_path: str) -> int:
    if config.data_source not in {"alpha_vantage", "synthetic", "csv"}:
        raise RuntimeError("Fonte dati non valida.")

    api_key = os.getenv(config.alpha_vantage_api_key_env)
    if not api_key:
        raise RuntimeError(
            f"Variabile ambiente {config.alpha_vantage_api_key_env} non impostata."
        )

    feed = AlphaVantageDailyFeed(api_key=api_key, outputsize=config.alpha_vantage_outputsize)
    payload = feed.fetch_csv(config.symbol)
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(payload, encoding="utf-8")
    print(f"Dati salvati in {destination}")
    return 0


def build_dashboard_file(
    config: BotConfig,
    mode: str,
    output_path: str | None = None,
    refresh_seconds: int = 0,
) -> tuple[Path, str]:
    destination = output_path or config.dashboard_path

    if mode in {"auto", "paper"} and config.broker == "paper":
        broker = PaperBroker.load(
            path=config.state_path,
            symbol=config.symbol,
            initial_cash=config.initial_cash,
            fee_bps=config.fee_bps,
        )
        if broker.snapshots:
            path = write_paper_dashboard(
                symbol=config.symbol,
                starting_cash=config.initial_cash,
                snapshots=broker.snapshots,
                trades=broker.trades,
                config=config,
                output_path=destination,
                risk_state=broker.risk_state,
                auto_refresh_seconds=refresh_seconds if refresh_seconds > 0 else None,
            )
            return path, "paper"
        if mode == "paper":
            raise RuntimeError(
                "Nessuno storico paper disponibile. Esegui prima run-once oppure usa --mode backtest."
            )

    feed = build_feed(config)
    bars = feed.get_bars(config.symbol)
    report = BacktestEngine(config).run(bars)
    return (
        write_backtest_dashboard(
            report,
            config=config,
            output_path=destination,
            auto_refresh_seconds=refresh_seconds if refresh_seconds > 0 else None,
        ),
        "backtest",
    )


def generate_dashboard(config: BotConfig, mode: str, output_path: str | None = None, refresh_seconds: int = 0) -> int:
    path, dashboard_type = build_dashboard_file(
        config=config,
        mode=mode,
        output_path=output_path,
        refresh_seconds=refresh_seconds,
    )
    print(f"Dashboard {dashboard_type} salvata: {path}")
    return 0


def update_dashboard_after_cycle(
    config: BotConfig,
    mode: str,
    output_path: str | None,
    refresh_seconds: int,
) -> None:
    if mode == "off":
        return
    path, dashboard_type = build_dashboard_file(
        config=config,
        mode=mode,
        output_path=output_path,
        refresh_seconds=refresh_seconds,
    )
    print(f"Dashboard {dashboard_type} aggiornata: {path}")


def serve_dashboard(
    config: BotConfig,
    mode: str,
    host: str,
    port: int,
    output_path: str | None = None,
    refresh_seconds: int = 15,
) -> int:
    server, url = create_dashboard_server(
        config=config,
        mode=mode,
        host=host,
        port=port,
        output_path=output_path,
        refresh_seconds=refresh_seconds,
    )
    print(f"Dashboard server attivo su {url}")
    print("Interrompi con Ctrl+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer dashboard fermato.")
    finally:
        server.server_close()
    return 0


def create_dashboard_server(
    config: BotConfig,
    mode: str,
    host: str,
    port: int,
    output_path: str | None = None,
    refresh_seconds: int = 15,
) -> tuple[ThreadingHTTPServer, str]:
    destination = Path(output_path or config.dashboard_path)
    build_dashboard_file(
        config=config,
        mode=mode,
        output_path=str(destination),
        refresh_seconds=refresh_seconds,
    )
    dashboard_name = destination.name

    class DashboardHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path not in {"/", f"/{dashboard_name}"}:
                self.send_error(HTTPStatus.NOT_FOUND, "Percorso non trovato")
                return

            try:
                generated = build_dashboard_file(
                    config=config,
                    mode=mode,
                    output_path=str(destination),
                    refresh_seconds=refresh_seconds,
                )[0]
                payload = generated.read_bytes()
            except Exception as exc:  # pragma: no cover - fallback operativa
                self.send_response(HTTPStatus.INTERNAL_SERVER_ERROR)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(str(exc).encode("utf-8"))
                return

            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:
            del format, args

    return ThreadingHTTPServer((host, port), DashboardHandler), f"http://{host}:{port}/"


def open_dashboard(
    config: BotConfig,
    mode: str,
    host: str,
    port: int,
    output_path: str | None = None,
    refresh_seconds: int = 15,
    open_delay_seconds: float = 0.35,
) -> int:
    server, url = create_dashboard_server(
        config=config,
        mode=mode,
        host=host,
        port=port,
        output_path=output_path,
        refresh_seconds=refresh_seconds,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(f"Dashboard server attivo su {url}")
    time.sleep(max(0.0, open_delay_seconds))
    opened = open_browser_url(url)
    if opened:
        print("Browser aperto automaticamente.")
    else:
        print(f"Apertura browser non riuscita. Apri manualmente: {url}")
    print("Interrompi con Ctrl+C")
    try:
        while thread.is_alive():
            thread.join(timeout=0.5)
    except KeyboardInterrupt:
        print("\nOpen dashboard fermato.")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)
    return 0


def open_browser_url(url: str) -> bool:
    try:
        return bool(webbrowser.open(url, new=2))
    except Exception:  # pragma: no cover - dipende dall'ambiente locale
        return False


def build_daemon_schedule(args: argparse.Namespace) -> DaemonSchedule:
    if args.schedule_mode == "interval" and (args.interval_seconds is None or args.interval_seconds <= 0):
        raise RuntimeError("Con schedule-mode=interval devi usare --interval-seconds > 0.")
    if args.schedule_mode != "interval" and args.interval_seconds is not None:
        raise RuntimeError("--interval-seconds e valido solo con schedule-mode=interval.")
    if args.schedule_mode == "market-close" and args.after_close_minutes < 0:
        raise RuntimeError("--after-close-minutes non puo essere negativo.")
    if args.poll_seconds <= 0:
        raise RuntimeError("--poll-seconds deve essere maggiore di zero.")
    if args.max_runs is not None and args.max_runs <= 0:
        raise RuntimeError("--max-runs deve essere maggiore di zero.")

    daily_times = parse_daily_times(args.daily_at) if args.schedule_mode == "daily" else ()
    return DaemonSchedule(
        mode=args.schedule_mode,
        daily_times=daily_times,
        interval_seconds=args.interval_seconds,
        after_close_minutes=args.after_close_minutes,
        run_weekends=args.run_weekends,
        respect_market_holidays=not args.ignore_market_holidays,
    )


def run_daemon(config: BotConfig, args: argparse.Namespace) -> int:
    schedule = build_daemon_schedule(args)
    runs_completed = 0

    print(f"Daemon attivo: {schedule_description(schedule)}")
    if args.dashboard_mode != "off":
        print(
            "Dashboard auto-update: "
            f"{args.dashboard_mode} -> {args.dashboard_output or config.dashboard_path}"
        )
    else:
        print("Dashboard auto-update: disabilitato")

    def execute_cycle() -> None:
        nonlocal runs_completed
        started_at = datetime.now().astimezone()
        print(f"[{started_at.isoformat()}] Avvio ciclo {runs_completed + 1}")
        run_once(config)
        update_dashboard_after_cycle(
            config=config,
            mode=args.dashboard_mode,
            output_path=args.dashboard_output,
            refresh_seconds=args.dashboard_refresh_seconds,
        )
        runs_completed += 1
        print(f"[{datetime.now().astimezone().isoformat()}] Ciclo {runs_completed} completato")

    try:
        if args.run_immediately:
            try:
                execute_cycle()
            except Exception:
                if args.stop_on_error:
                    raise
                print(f"[{datetime.now().astimezone().isoformat()}] Ciclo immediato fallito, il daemon continua.")
            if args.max_runs is not None and runs_completed >= args.max_runs:
                print("Daemon terminato: raggiunto max-runs.")
                return 0

        next_run = next_run_after(datetime.now().astimezone(), schedule)
        print(f"Prossimo ciclo previsto: {next_run.isoformat()}")

        while True:
            now = datetime.now().astimezone()
            seconds_until_run = (next_run - now).total_seconds()
            if seconds_until_run <= 0:
                try:
                    execute_cycle()
                except Exception:
                    if args.stop_on_error:
                        raise
                    print(f"[{datetime.now().astimezone().isoformat()}] Ciclo fallito, il daemon continua.")
                if args.max_runs is not None and runs_completed >= args.max_runs:
                    print("Daemon terminato: raggiunto max-runs.")
                    return 0
                next_run = next_run_after(datetime.now().astimezone(), schedule)
                print(f"Prossimo ciclo previsto: {next_run.isoformat()}")
                continue

            sleep_seconds = min(args.poll_seconds, max(0.5, seconds_until_run))
            time.sleep(sleep_seconds)
    except KeyboardInterrupt:
        print("\nDaemon fermato.")
        return 0


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    config = load_config(args)

    if args.command == "backtest":
        return run_backtest(config, save_dashboard=args.save_dashboard, refresh_seconds=0)
    if args.command == "run-once":
        return run_once(config)
    if args.command == "dashboard":
        return generate_dashboard(
            config,
            mode=args.mode,
            output_path=args.output,
            refresh_seconds=args.refresh_seconds,
        )
    if args.command == "serve-dashboard":
        return serve_dashboard(
            config,
            mode=args.mode,
            host=args.host,
            port=args.port,
            output_path=args.output,
            refresh_seconds=args.refresh_seconds,
        )
    if args.command == "open-dashboard":
        return open_dashboard(
            config,
            mode=args.mode,
            host=args.host,
            port=args.port,
            output_path=args.output,
            refresh_seconds=args.refresh_seconds,
            open_delay_seconds=args.open_delay_seconds,
        )
    if args.command == "run-daemon":
        return run_daemon(config, args)
    if args.command == "download":
        return download_data(config, args.output)
    parser.error("Comando non riconosciuto.")
    return 2
