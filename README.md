# sp500-bot

Bot Python trend-following per operare sul mercato USA usando di default fondi fake.

Nota pratica: l'indice S&P 500 (`SPX`) non si compra come un'azione. Per questo il bot usa `SPY` come default, cioe un ETF che replica l'indice ed e realmente negoziabile. Se hai dati premium puoi comunque usare `SPX` per il segnale.

## Cosa fa

- usa una strategia semplice di trend-following basata su media mobile veloce, media mobile lenta e momentum
- filtra i segnali quando la volatilita annualizzata e fuori regime
- protegge le posizioni con stop loss, trailing stop e kill switch sul drawdown
- fa paper trading locale di default con stato persistente su file JSON
- genera una dashboard HTML locale con equity curve, drawdown e storico trade
- puo servire la dashboard su HTTP locale con refresh automatico del browser
- puo aprire automaticamente la dashboard nel browser locale
- puo girare come daemon schedulato e aggiornare automaticamente trading e dashboard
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

Generare una dashboard HTML con refresh automatico ogni 15 secondi:

```bash
python3 -m sp500_bot dashboard --refresh-seconds 15
```

Servire la dashboard su `http://127.0.0.1:8000/` con refresh automatico e rigenerazione dati a ogni reload:

```bash
python3 -m sp500_bot serve-dashboard
```

Avviare server dashboard e aprire subito il browser:

```bash
python3 -m sp500_bot open-dashboard
```

Eseguire il bot come daemon usando la chiusura USA piu 10 minuti e aggiornare la dashboard dopo ogni ciclo:

```bash
python3 -m sp500_bot run-daemon --run-immediately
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

La dashboard e un file HTML senza dipendenze frontend esterne. Puo essere:

- salvata come file statico
- salvata con auto-refresh HTML
- servita su HTTP locale con rigenerazione a ogni richiesta
- aggiornata automaticamente dal daemon dopo ogni run

Mostra:

- equity curve
- drawdown
- metriche principali
- storico trade recente
- parametri attivi di strategia e risk management

Path di default:

```bash
state/dashboard.html
```

Comando base per il file HTML:

```bash
python3 -m sp500_bot dashboard
```

Comando con refresh browser:

```bash
python3 -m sp500_bot dashboard --refresh-seconds 15
```

Comando server locale:

```bash
python3 -m sp500_bot serve-dashboard --host 127.0.0.1 --port 8000 --refresh-seconds 15
```

Comando apertura automatica browser:

```bash
python3 -m sp500_bot open-dashboard --host 127.0.0.1 --port 8000 --refresh-seconds 15
```

## Daemon

`run-daemon` esegue `run-once` in loop e, per default, aggiorna anche la dashboard HTML.

Modalita disponibili:

- `market-close`: default, pianifica il ciclo a chiusura mercato USA `16:00 America/New_York` piu `--after-close-minutes`
- `daily`: usa orari locali fissi, per esempio `22:10`
- `interval`: esegue un ciclo ogni `N` secondi, utile per test o demo

Calendario NYSE:

- il daemon salta weekend e festivita NYSE per default
- puoi disabilitare il filtro con `--ignore-market-holidays`
- il calendario copre le festivita regolari NYSE, non le chiusure straordinarie

Esempi:

Daemon default con primo giro immediato:

```bash
python3 -m sp500_bot run-daemon --run-immediately
```

Daemon a orario locale fisso:

```bash
python3 -m sp500_bot run-daemon --schedule-mode daily --daily-at 22:10
```

Daemon con due orari giornalieri:

```bash
python3 -m sp500_bot run-daemon --schedule-mode daily --daily-at 12:30 --daily-at 22:10
```

Daemon a intervalli di 60 secondi, fermandosi dopo 3 run:

```bash
python3 -m sp500_bot run-daemon --schedule-mode interval --interval-seconds 60 --run-immediately --max-runs 3
```

Daemon senza aggiornare la dashboard:

```bash
python3 -m sp500_bot run-daemon --dashboard-mode off
```

Daemon ignorando il calendario NYSE:

```bash
python3 -m sp500_bot run-daemon --ignore-market-holidays
```

## Comandi utili

Se hai installato il package con `pip install -e .`, puoi usare sia `python3 -m sp500_bot` sia `sp500-bot`.

Help generale:

```bash
python3 -m sp500_bot --help
```

Help di un comando:

```bash
python3 -m sp500_bot backtest --help
python3 -m sp500_bot dashboard --help
python3 -m sp500_bot serve-dashboard --help
python3 -m sp500_bot open-dashboard --help
python3 -m sp500_bot run-daemon --help
```

Backtest sintetico:

```bash
python3 -m sp500_bot backtest
```

Backtest con dashboard:

```bash
python3 -m sp500_bot backtest --save-dashboard
```

Backtest usando config JSON:

```bash
python3 -m sp500_bot --config config/paper.example.json backtest
```

Backtest usando dati CSV locali:

```bash
python3 -m sp500_bot --data-source csv --data-path data/spy.csv backtest
```

Backtest usando Alpha Vantage:

```bash
python3 -m sp500_bot --data-source alpha_vantage --symbol SPY backtest
```

Esecuzione singola su conto paper locale:

```bash
python3 -m sp500_bot run-once
```

Esecuzione singola con short abilitato:

```bash
python3 -m sp500_bot --allow-short run-once
```

Dashboard paper se disponibile, altrimenti fallback su backtest:

```bash
python3 -m sp500_bot dashboard --mode auto
```

Dashboard forzata da storico paper:

```bash
python3 -m sp500_bot dashboard --mode paper
```

Dashboard forzata da backtest:

```bash
python3 -m sp500_bot dashboard --mode backtest
```

Dashboard su path custom:

```bash
python3 -m sp500_bot dashboard --output state/my-dashboard.html
```

Dashboard con refresh browser:

```bash
python3 -m sp500_bot dashboard --refresh-seconds 10
```

Server dashboard locale:

```bash
python3 -m sp500_bot serve-dashboard
```

Server dashboard su porta custom:

```bash
python3 -m sp500_bot serve-dashboard --port 8080 --refresh-seconds 5
```

Server dashboard con apertura browser:

```bash
python3 -m sp500_bot open-dashboard --port 8080 --refresh-seconds 5
```

Daemon su chiusura mercato USA con dashboard aggiornata:

```bash
python3 -m sp500_bot run-daemon --run-immediately
```

Daemon giornaliero a orario locale:

```bash
python3 -m sp500_bot run-daemon --schedule-mode daily --daily-at 22:10
```

Daemon intervallato per test rapido:

```bash
python3 -m sp500_bot run-daemon --schedule-mode interval --interval-seconds 5 --run-immediately --max-runs 2
```

Daemon con calendario NYSE disabilitato:

```bash
python3 -m sp500_bot run-daemon --ignore-market-holidays
```

Scaricare dati da Alpha Vantage:

```bash
python3 -m sp500_bot --data-source alpha_vantage --symbol SPY download --output data/spy.csv
```

Trading con Alpaca paper:

```bash
python3 -m sp500_bot --data-source alpha_vantage --broker alpaca-paper run-once
```

Trading con Alpaca live:

```bash
python3 -m sp500_bot --data-source alpha_vantage --broker alpaca-live --allow-live-trading run-once
```

Eseguire i test:

```bash
python3 -m unittest discover -s tests -v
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
