# Trading Monitor

FastAPI service that watches your Alpaca paper portfolio, sends Telegram alerts and a daily mid-day report, scans for unusual movers, and backtests stop-loss / take-profit rules.

> ⚠️ **Paper trading only.** Nothing here is investment advice. The scanner surfaces candidates by volume + momentum — these are *not* buy signals.

## What it does

- **Mid-day report** (cron, Mon–Fri) → Telegram: equity, P&L, positions, alerts, news per ticker
- **Real-time alerts** via Alpaca websocket on unusual moves on held positions
- **Movers scanner** — flags unusual volume + intraday momentum on a watchlist
- **Backtester** — replays daily bars against your SL/TP thresholds
- **REST API** — `/positions`, `/account`, `/news`, `/scan/movers`, `/report/now`, `/backtest`

## Setup

1. **Alpaca paper keys** → https://app.alpaca.markets/paper/dashboard/overview
2. **Telegram bot**:
   - Message [@BotFather](https://t.me/BotFather) → `/newbot` → copy token
   - Message your bot once, then visit `https://api.telegram.org/bot<TOKEN>/getUpdates` to get your `chat_id`
3. Copy env: `cp .env.example .env` and fill in values

## Run locally

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8080
```

You should get a "🚀 Trading monitor online" Telegram message immediately.

Trigger a report on demand:
```bash
curl -X POST http://localhost:8080/report/now
```

## Deploy to Fly.io

```bash
fly launch --no-deploy   # accept defaults, but skip Postgres
fly secrets set \
  ALPACA_API_KEY=xxx \
  ALPACA_SECRET_KEY=xxx \
  TELEGRAM_BOT_TOKEN=xxx \
  TELEGRAM_CHAT_ID=xxx
fly deploy
```

Tail logs:
```bash
fly logs
```

## Tuning

All thresholds live in `.env`:
- `UNUSUAL_MOVE_PCT` — % move that fires an alert (default 3%)
- `STOP_LOSS_PCT` / `TAKE_PROFIT_PCT` — position-level alert triggers
- `MAX_POSITION_PCT` — concentration warning
- `SCANNER_VOLUME_MULTIPLIER` — how much above prev-day volume to flag

Run a backtest to find sensible thresholds:
```bash
curl -X POST http://localhost:8080/backtest -H 'content-type: application/json' \
  -d '["AAPL","NVDA","TSLA","META","GOOG"]'
```

## What's intentionally not here (yet)

- **ML "predict next movers"** — I left this out on purpose. A real predictor needs walk-forward validation, leakage checks, and probably alternative data (options flow, dark pool prints). The scanner is the honest v1: surface candidates from volume + momentum, you decide.
- **Order execution** — read-only by design. Add `trading.submit_order(...)` if/when you want to act on alerts.
- **Multi-user** — single-account, single Telegram chat.

## Project layout

```
app/
├── main.py           FastAPI app + lifespan
├── config.py         pydantic-settings
├── alpaca_client.py  account, positions, news, bars
├── stream.py         websocket → real-time alerts
├── analyzer.py       alert rules + report formatting
├── scanner.py        unusual volume / momentum scan
├── scheduler.py      APScheduler cron jobs
├── backtest.py       SL/TP replay
└── telegram_bot.py   send messages
```
