from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from sp500_bot.broker import AlpacaBroker, PaperBroker
from sp500_bot.config import BotConfig
from sp500_bot.data import AlphaVantageDailyFeed, CsvDailyBarFeed, MarketDataFeed, SyntheticTrendFeed
from sp500_bot.dashboard import write_backtest_dashboard, write_paper_dashboard
from sp500_bot.engine import BacktestEngine, evaluate_last_signal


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


def run_backtest(config: BotConfig, save_dashboard: bool = False, output_path: str | None = None) -> int:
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


def generate_dashboard(config: BotConfig, mode: str, output_path: str | None = None) -> int:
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
            )
            print(f"Dashboard paper salvata: {path}")
            return 0
        if mode == "paper":
            raise RuntimeError(
                "Nessuno storico paper disponibile. Esegui prima run-once oppure usa --mode backtest."
            )

    feed = build_feed(config)
    bars = feed.get_bars(config.symbol)
    report = BacktestEngine(config).run(bars)
    path = write_backtest_dashboard(report, config=config, output_path=destination)
    print(f"Dashboard backtest salvata: {path}")
    return 0


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    config = load_config(args)

    if args.command == "backtest":
        return run_backtest(config, save_dashboard=args.save_dashboard)
    if args.command == "run-once":
        return run_once(config)
    if args.command == "dashboard":
        return generate_dashboard(config, mode=args.mode, output_path=args.output)
    if args.command == "download":
        return download_data(config, args.output)
    parser.error("Comando non riconosciuto.")
    return 2
