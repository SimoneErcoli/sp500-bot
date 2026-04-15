# sp500-bot

Bot Python trend-following per operare sul mercato USA usando di default fondi fake.

Nota pratica: l'indice S&P 500 (`SPX`) non si compra come un'azione. Per questo il bot usa `SPY` come default, cioe un ETF che replica l'indice ed e realmente negoziabile. Se hai dati premium puoi comunque usare `SPX` per il segnale.

## Cosa fa

- usa una strategia semplice di trend-following basata su media mobile veloce, media mobile lenta e momentum
- filtra i segnali quando la volatilita annualizzata e fuori regime
- protegge le posizioni con stop loss, trailing stop e kill switch sul drawdown
- fa paper trading locale di default con stato persistente su file JSON
- genera una dashboard HTML locale con equity curve, drawdown e storico trade
- supporta `synthetic`, `csv` e `alpha_vantage` come fonti dati
- include un adapter `alpaca-paper` e `alpaca-live` per passare in futuro a ordini reali
- blocca il live trading se non abiliti esplicitamente `allow_live_trading`

## Struttura

- `src/sp500_bot/data.py`: feed dati
- `src/sp500_bot/strategy.py`: strategia e risk manager
- `src/sp500_bot/broker.py`: paper broker locale e adapter Alpaca
- `src/sp500_bot/engine.py`: backtest
- `src/sp500_bot/cli.py`: CLI
- `config/paper.example.json`: esempio configurazione

## Avvio

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env
```

Per i comandi che usano Alpha Vantage o Alpaca devi esportare le variabili ambiente:

```bash
export ALPHAVANTAGE_API_KEY="..."
export ALPACA_API_KEY="..."
export ALPACA_API_SECRET="..."
```

## Esempi

Backtest veloce con dati sintetici:

```bash
python3 -m sp500_bot backtest
```

Backtest con dashboard HTML:

```bash
python3 -m sp500_bot backtest --save-dashboard
```

Valutazione singola e aggiornamento conto paper locale:

```bash
python3 -m sp500_bot run-once
```

Generare la dashboard dalle performance paper salvate. Se non esiste storico paper, il comando ripiega sul backtest:

```bash
python3 -m sp500_bot dashboard
```

Usare dati reali giornalieri da Alpha Vantage su `SPY`:

```bash
python3 -m sp500_bot --data-source alpha_vantage --symbol SPY backtest
```

Scaricare i dati in CSV per un backtest ripetibile:

```bash
python3 -m sp500_bot --data-source alpha_vantage --symbol SPY download --output data/spy.csv
python3 -m sp500_bot --data-source csv --data-path data/spy.csv backtest
```

Eseguire il bot contro Alpaca in paper trading:

```bash
python3 -m sp500_bot --data-source alpha_vantage --broker alpaca-paper run-once
```

Eseguire il bot contro Alpaca live:

```bash
python3 -m sp500_bot --data-source alpha_vantage --broker alpaca-live --allow-live-trading run-once
```

## Configurazione

Puoi partire da `config/paper.example.json`:

```json
{
  "symbol": "SPY",
  "initial_cash": 100000.0,
  "broker": "paper",
  "data_source": "synthetic",
  "data_path": null,
  "state_path": "state/paper_account.json",
  "dashboard_path": "state/dashboard.html",
  "snapshot_history_limit": 750,
  "fee_bps": 1.0,
  "alpha_vantage_outputsize": "compact",
  "allow_live_trading": false,
  "strategy": {
    "fast_window": 20,
    "slow_window": 50,
    "momentum_window": 20,
    "volatility_window": 20,
    "min_trend_gap": 0.002,
    "min_annualized_volatility": 0.08,
    "max_annualized_volatility": 0.35,
    "allow_short": false
  },
  "risk": {
    "max_allocation": 0.95,
    "rebalance_threshold": 0.1,
    "stop_loss_pct": 0.07,
    "trailing_stop_pct": 0.08,
    "max_drawdown_pct": 0.2
  }
}
```

Uso con config:

```bash
python3 -m sp500_bot --config config/paper.example.json backtest
```

## Logica strategica

Il motore genera:

- `long` quando SMA veloce > SMA lenta e il momentum e positivo
- `flat` se la volatilita annualizzata e troppo bassa o troppo alta
- `flat` quando il vantaggio statistico non e chiaro
- `short` solo se `allow_short=true`

Il risk manager:

- limita l'esposizione massima
- evita ribilanciamenti troppo piccoli
- chiude la posizione se scatta lo stop loss
- segue il massimo favorevole con trailing stop su long e il minimo favorevole su short
- ferma il bot se il drawdown supera la soglia massima

## Dashboard

La dashboard e un file HTML statico, senza dipendenze frontend esterne. Mostra:

- equity curve
- drawdown
- metriche principali
- storico trade recente
- parametri attivi di strategia e risk management

Path di default:

```bash
state/dashboard.html
```

## Test

```bash
python3 -m unittest discover -s tests -v
```

## Limiti

- questa e una base tecnica, non una strategia pronta per produzione
- `run-once` su dati giornalieri ha senso se schedulato una volta al giorno dopo la chiusura USA
- Alpha Vantage puo avere limiti di piano e di rate limit
- l'adapter Alpaca usa ordini market: in reale devi aggiungere controlli su slippage, calendario, orari, retry e audit trail
- nessuna garanzia di profitto: prima di usare fondi reali serve una fase seria di validazione, monitoraggio e gestione rischio
