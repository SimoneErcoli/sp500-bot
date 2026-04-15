from __future__ import annotations

from collections.abc import Sequence
from html import escape
from pathlib import Path

from sp500_bot.config import BotConfig
from sp500_bot.engine import compute_max_drawdown
from sp500_bot.models import BacktestReport, PortfolioSnapshot, RiskState, TradeFill


def _currency(value: float) -> str:
    return f"${value:,.2f}"


def _percent(value: float) -> str:
    return f"{value:.2f}%"


def _equity_returns(snapshots: Sequence[PortfolioSnapshot]) -> list[float]:
    returns: list[float] = []
    for previous, current in zip(snapshots, snapshots[1:]):
        if previous.equity == 0:
            returns.append(0.0)
            continue
        returns.append(((current.equity / previous.equity) - 1) * 100)
    return returns


def _line_path(values: Sequence[float], width: int, height: int, padding: int = 20) -> str:
    if not values:
        return ""

    min_value = min(values)
    max_value = max(values)
    span = max(max_value - min_value, 1e-9)
    inner_width = width - (padding * 2)
    inner_height = height - (padding * 2)

    points: list[str] = []
    for index, value in enumerate(values):
        x = padding if len(values) == 1 else padding + (index * inner_width / (len(values) - 1))
        normalized = (value - min_value) / span
        y = padding + inner_height - (normalized * inner_height)
        points.append(f"{x:.2f},{y:.2f}")
    return " ".join(points)


def _area_path(values: Sequence[float], width: int, height: int, padding: int = 20) -> str:
    if not values:
        return ""
    line = _line_path(values, width, height, padding)
    baseline = height - padding
    first_x = float(line.split(" ")[0].split(",")[0])
    last_x = float(line.split(" ")[-1].split(",")[0])
    return f"{line} {last_x:.2f},{baseline:.2f} {first_x:.2f},{baseline:.2f}"


def _build_trade_rows(trades: Sequence[TradeFill], limit: int = 12) -> str:
    if not trades:
        return (
            "<tr><td colspan='5' class='empty-state'>Nessun trade registrato.</td></tr>"
        )

    rows: list[str] = []
    for trade in reversed(trades[-limit:]):
        rows.append(
            "<tr>"
            f"<td>{escape(trade.timestamp.date().isoformat())}</td>"
            f"<td class='pill pill-{escape(trade.side.value)}'>{escape(trade.side.value)}</td>"
            f"<td>{trade.quantity}</td>"
            f"<td>{_currency(trade.price)}</td>"
            f"<td>{_currency(trade.fees)}</td>"
            "</tr>"
        )
    return "".join(rows)


def render_dashboard_html(
    *,
    title: str,
    subtitle: str,
    symbol: str,
    starting_cash: float,
    snapshots: Sequence[PortfolioSnapshot],
    trades: Sequence[TradeFill],
    config: BotConfig,
    risk_state: RiskState | None = None,
    auto_refresh_seconds: int | None = None,
) -> str:
    if not snapshots:
        raise RuntimeError("Servono snapshot per costruire la dashboard.")

    latest = snapshots[-1]
    total_return = ((latest.equity / starting_cash) - 1) * 100 if starting_cash else 0.0
    max_drawdown = compute_max_drawdown(snapshots) * 100
    daily_returns = _equity_returns(snapshots)
    best_day = max(daily_returns) if daily_returns else 0.0
    worst_day = min(daily_returns) if daily_returns else 0.0
    drawdowns: list[float] = []
    peak = 0.0
    for snapshot in snapshots:
        peak = max(peak, snapshot.equity)
        drawdowns.append(0.0 if peak == 0 else max(0.0, (1 - (snapshot.equity / peak)) * 100))

    equity_path = _line_path([snapshot.equity for snapshot in snapshots], width=900, height=280)
    drawdown_path = _area_path(drawdowns, width=900, height=220)
    trailing_text = "n/a"
    if risk_state:
        if latest.position_qty > 0 and risk_state.trailing_high_price is not None:
            trailing_text = _currency(risk_state.trailing_high_price * (1 - config.risk.trailing_stop_pct))
        elif latest.position_qty < 0 and risk_state.trailing_low_price is not None:
            trailing_text = _currency(risk_state.trailing_low_price * (1 + config.risk.trailing_stop_pct))

    refresh_meta = ""
    refresh_badge = "<div class='meta-chip'>Refresh browser: manuale</div>"
    if auto_refresh_seconds and auto_refresh_seconds > 0:
        refresh_meta = f'  <meta http-equiv="refresh" content="{auto_refresh_seconds}">\n'
        refresh_badge = f"<div class='meta-chip'>Refresh browser: ogni {auto_refresh_seconds}s</div>"

    return f"""<!doctype html>
<html lang="it">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
{refresh_meta}  <meta http-equiv="cache-control" content="no-cache, no-store, must-revalidate">
  <meta http-equiv="pragma" content="no-cache">
  <meta http-equiv="expires" content="0">
  <title>{escape(title)}</title>
  <style>
    :root {{
      --ink: #12243c;
      --cream: #f7f0e6;
      --card: rgba(255, 251, 244, 0.88);
      --line: rgba(18, 36, 60, 0.12);
      --accent: #d86733;
      --accent-2: #0d7a72;
      --accent-3: #cfa54e;
      --shadow: 0 24px 70px rgba(18, 36, 60, 0.16);
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      min-height: 100vh;
      font-family: "Avenir Next", "Segoe UI", sans-serif;
      color: var(--ink);
      background:
        radial-gradient(circle at top left, rgba(216, 103, 51, 0.18), transparent 28%),
        radial-gradient(circle at right 15%, rgba(13, 122, 114, 0.18), transparent 24%),
        linear-gradient(135deg, #f1e7d8 0%, #f8f3ec 40%, #e9efe9 100%);
    }}
    .shell {{
      max-width: 1240px;
      margin: 0 auto;
      padding: 32px 20px 48px;
    }}
    .hero {{
      padding: 28px;
      border-radius: 28px;
      background:
        linear-gradient(160deg, rgba(18, 36, 60, 0.94), rgba(30, 63, 88, 0.96)),
        linear-gradient(120deg, rgba(216, 103, 51, 0.28), transparent 50%);
      color: #fff6ee;
      box-shadow: var(--shadow);
      position: relative;
      overflow: hidden;
    }}
    .hero::after {{
      content: "";
      position: absolute;
      inset: auto -8% -30% auto;
      width: 280px;
      height: 280px;
      background: radial-gradient(circle, rgba(207, 165, 78, 0.26), transparent 68%);
      transform: rotate(12deg);
    }}
    .eyebrow {{
      letter-spacing: 0.18em;
      text-transform: uppercase;
      font-size: 12px;
      color: rgba(255, 246, 238, 0.78);
      margin-bottom: 12px;
    }}
    h1 {{
      margin: 0 0 8px;
      font-family: "Iowan Old Style", "Palatino Linotype", serif;
      font-size: clamp(2rem, 4vw, 3.8rem);
      line-height: 0.98;
      max-width: 10ch;
    }}
    .subtitle {{
      max-width: 60ch;
      margin: 0;
      color: rgba(255, 246, 238, 0.88);
      font-size: 1rem;
      line-height: 1.55;
    }}
    .meta {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin-top: 20px;
    }}
    .meta-chip {{
      padding: 10px 14px;
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.08);
      border: 1px solid rgba(255, 255, 255, 0.12);
      font-size: 0.92rem;
    }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(12, minmax(0, 1fr));
      gap: 18px;
      margin-top: 22px;
    }}
    .card {{
      grid-column: span 12;
      padding: 22px;
      border-radius: 24px;
      background: var(--card);
      border: 1px solid rgba(255, 255, 255, 0.58);
      box-shadow: var(--shadow);
      backdrop-filter: blur(12px);
    }}
    .metrics {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 14px;
    }}
    .metric {{
      padding: 18px;
      border-radius: 18px;
      background: linear-gradient(180deg, rgba(255,255,255,0.72), rgba(255,255,255,0.36));
      border: 1px solid var(--line);
    }}
    .metric-label {{
      font-size: 0.8rem;
      letter-spacing: 0.12em;
      text-transform: uppercase;
      color: rgba(18, 36, 60, 0.58);
      margin-bottom: 10px;
    }}
    .metric-value {{
      font-size: clamp(1.4rem, 2vw, 2.3rem);
      line-height: 1;
      font-weight: 700;
    }}
    .metric-foot {{
      margin-top: 10px;
      color: rgba(18, 36, 60, 0.72);
      font-size: 0.92rem;
    }}
    .card-title {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 12px;
      margin-bottom: 14px;
    }}
    .card-title h2 {{
      margin: 0;
      font-family: "Iowan Old Style", "Palatino Linotype", serif;
      font-size: 1.5rem;
    }}
    .muted {{
      color: rgba(18, 36, 60, 0.62);
      font-size: 0.94rem;
    }}
    .chart-wrap {{
      border-radius: 20px;
      overflow: hidden;
      background:
        linear-gradient(180deg, rgba(255,255,255,0.55), rgba(255,255,255,0.24)),
        linear-gradient(135deg, rgba(216, 103, 51, 0.08), rgba(13, 122, 114, 0.08));
      border: 1px solid var(--line);
    }}
    svg {{
      display: block;
      width: 100%;
      height: auto;
    }}
    .chart-grid line {{
      stroke: rgba(18, 36, 60, 0.08);
      stroke-width: 1;
    }}
    .equity-line {{
      fill: none;
      stroke: var(--accent);
      stroke-width: 4;
      stroke-linecap: round;
      stroke-linejoin: round;
    }}
    .drawdown-area {{
      fill: rgba(13, 122, 114, 0.24);
      stroke: var(--accent-2);
      stroke-width: 3;
      stroke-linejoin: round;
    }}
    .side-card {{
      display: grid;
      gap: 12px;
    }}
    .detail-row {{
      display: flex;
      justify-content: space-between;
      gap: 16px;
      padding: 12px 0;
      border-bottom: 1px solid var(--line);
      font-size: 0.95rem;
    }}
    .detail-row:last-child {{
      border-bottom: 0;
      padding-bottom: 0;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.95rem;
    }}
    th, td {{
      padding: 12px 10px;
      text-align: left;
      border-bottom: 1px solid var(--line);
    }}
    th {{
      color: rgba(18, 36, 60, 0.56);
      text-transform: uppercase;
      font-size: 0.78rem;
      letter-spacing: 0.1em;
    }}
    .pill {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-width: 64px;
      padding: 6px 10px;
      border-radius: 999px;
      font-size: 0.82rem;
      text-transform: uppercase;
      letter-spacing: 0.08em;
    }}
    .pill-buy {{
      background: rgba(13, 122, 114, 0.12);
      color: #09564f;
    }}
    .pill-sell {{
      background: rgba(216, 103, 51, 0.14);
      color: #8c3e1c;
    }}
    .empty-state {{
      color: rgba(18, 36, 60, 0.58);
      font-style: italic;
    }}
    .span-8 {{ grid-column: span 8; }}
    .span-4 {{ grid-column: span 4; }}
    .span-6 {{ grid-column: span 6; }}
    @media (max-width: 980px) {{
      .metrics {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
      .span-8, .span-4, .span-6 {{ grid-column: span 12; }}
    }}
    @media (max-width: 640px) {{
      .shell {{ padding-inline: 14px; }}
      .hero, .card {{ padding: 18px; border-radius: 20px; }}
      .metrics {{ grid-template-columns: 1fr; }}
      .meta-chip {{ width: 100%; }}
    }}
  </style>
</head>
<body>
  <main class="shell">
    <section class="hero">
      <div class="eyebrow">SP500 Bot Performance Dashboard</div>
      <h1>{escape(title)}</h1>
      <p class="subtitle">{escape(subtitle)}</p>
      <div class="meta">
        <div class="meta-chip">Simbolo: {escape(symbol)}</div>
        <div class="meta-chip">Ultimo update: {escape(latest.timestamp.isoformat())}</div>
        <div class="meta-chip">Trade registrati: {len(trades)}</div>
        <div class="meta-chip">Trailing stop attivo: {escape(trailing_text)}</div>
        {refresh_badge}
      </div>
    </section>

    <section class="grid">
      <div class="card">
        <div class="metrics">
          <article class="metric">
            <div class="metric-label">Equity</div>
            <div class="metric-value">{_currency(latest.equity)}</div>
            <div class="metric-foot">Cash {_currency(latest.cash)}</div>
          </article>
          <article class="metric">
            <div class="metric-label">Total Return</div>
            <div class="metric-value">{_percent(total_return)}</div>
            <div class="metric-foot">Da {_currency(starting_cash)} iniziali</div>
          </article>
          <article class="metric">
            <div class="metric-label">Max Drawdown</div>
            <div class="metric-value">{_percent(max_drawdown)}</div>
            <div class="metric-foot">Worst day {_percent(worst_day)}</div>
          </article>
          <article class="metric">
            <div class="metric-label">Exposure</div>
            <div class="metric-value">{_percent(latest.exposure * 100)}</div>
            <div class="metric-foot">Best day {_percent(best_day)}</div>
          </article>
        </div>
      </div>

      <section class="card span-8">
        <div class="card-title">
          <h2>Equity Curve</h2>
          <div class="muted">{len(snapshots)} snapshot</div>
        </div>
        <div class="chart-wrap">
          <svg viewBox="0 0 900 280" role="img" aria-label="Equity curve">
            <g class="chart-grid">
              <line x1="20" y1="40" x2="880" y2="40"></line>
              <line x1="20" y1="140" x2="880" y2="140"></line>
              <line x1="20" y1="240" x2="880" y2="240"></line>
            </g>
            <polyline class="equity-line" points="{equity_path}"></polyline>
          </svg>
        </div>
      </section>

      <aside class="card span-4">
        <div class="card-title">
          <h2>Risk Lens</h2>
          <div class="muted">Strategia attiva</div>
        </div>
        <div class="side-card">
          <div class="detail-row"><span>Fast SMA</span><strong>{config.strategy.fast_window}</strong></div>
          <div class="detail-row"><span>Slow SMA</span><strong>{config.strategy.slow_window}</strong></div>
          <div class="detail-row"><span>Momentum window</span><strong>{config.strategy.momentum_window}</strong></div>
          <div class="detail-row"><span>Vol regime</span><strong>{_percent(config.strategy.min_annualized_volatility * 100)} / {_percent(config.strategy.max_annualized_volatility * 100)}</strong></div>
          <div class="detail-row"><span>Stop loss</span><strong>{_percent(config.risk.stop_loss_pct * 100)}</strong></div>
          <div class="detail-row"><span>Trailing stop</span><strong>{_percent(config.risk.trailing_stop_pct * 100)}</strong></div>
          <div class="detail-row"><span>Kill switch</span><strong>{"ON" if risk_state and risk_state.kill_switch_active else "OFF"}</strong></div>
        </div>
      </aside>

      <section class="card span-6">
        <div class="card-title">
          <h2>Drawdown</h2>
          <div class="muted">Curva di stress</div>
        </div>
        <div class="chart-wrap">
          <svg viewBox="0 0 900 220" role="img" aria-label="Drawdown curve">
            <g class="chart-grid">
              <line x1="20" y1="30" x2="880" y2="30"></line>
              <line x1="20" y1="100" x2="880" y2="100"></line>
              <line x1="20" y1="190" x2="880" y2="190"></line>
            </g>
            <polygon class="drawdown-area" points="{drawdown_path}"></polygon>
          </svg>
        </div>
      </section>

      <section class="card span-6">
        <div class="card-title">
          <h2>Recent Trades</h2>
          <div class="muted">Ultimi {min(len(trades), 12)} eventi</div>
        </div>
        <table>
          <thead>
            <tr>
              <th>Data</th>
              <th>Side</th>
              <th>Qty</th>
              <th>Prezzo</th>
              <th>Fee</th>
            </tr>
          </thead>
          <tbody>
            {_build_trade_rows(trades)}
          </tbody>
        </table>
      </section>
    </section>
  </main>
</body>
</html>
"""


def write_dashboard_html(output_path: str | Path, html: str) -> Path:
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(html, encoding="utf-8")
    return destination


def write_backtest_dashboard(
    report: BacktestReport,
    config: BotConfig,
    output_path: str | Path,
    auto_refresh_seconds: int | None = None,
) -> Path:
    html = render_dashboard_html(
        title=f"{report.symbol} Backtest",
        subtitle="Vista locale delle performance del modello trend-following su equity curve, drawdown e attività di trading.",
        symbol=report.symbol,
        starting_cash=report.starting_cash,
        snapshots=report.snapshots,
        trades=report.trades,
        config=config,
        auto_refresh_seconds=auto_refresh_seconds,
    )
    return write_dashboard_html(output_path, html)


def write_paper_dashboard(
    *,
    symbol: str,
    starting_cash: float,
    snapshots: Sequence[PortfolioSnapshot],
    trades: Sequence[TradeFill],
    config: BotConfig,
    output_path: str | Path,
    risk_state: RiskState | None = None,
    auto_refresh_seconds: int | None = None,
) -> Path:
    html = render_dashboard_html(
        title=f"{symbol} Paper Account",
        subtitle="Performance del conto paper persistito su file locale, utile per monitorare la strategia tra un run e l'altro.",
        symbol=symbol,
        starting_cash=starting_cash,
        snapshots=snapshots,
        trades=trades,
        config=config,
        risk_state=risk_state,
        auto_refresh_seconds=auto_refresh_seconds,
    )
    return write_dashboard_html(output_path, html)
