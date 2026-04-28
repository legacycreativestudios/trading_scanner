# MTF Signal Scanner

A TradingView multi-timeframe confluence scanner with a full web UI.

## Setup

```bash
pip install -r requirements.txt
```

## Run

```bash
cd app
uvicorn main:app --reload --port 8000
```

Then open: **http://localhost:8000**

## API Endpoints

### Scan a market
```
GET /api/scan?market=crypto&filter=strong_buy&min_alignment=75
```

**Parameters:**
- `market` — `crypto` | `forex` | `stocks`
- `filter` — `all` | `buy` | `strong_buy` | `sell` | `strong_sell`
- `min_alignment` — integer 0–100 (% of timeframes aligned)

### Single pair analysis
```
GET /api/pair?symbol=BTCUSDT&market=crypto
```

### List all markets
```
GET /api/markets
```

## How It Works

For each symbol, the scanner fetches TradingView's technical rating across **8 timeframes**:
`1m, 5m, 15m, 1h, 4h, 1d, 1w, 1M`

It then computes an **alignment score** (% of timeframes agreeing on direction) and an overall signal:

| Score       | Signal      |
|-------------|-------------|
| 100% BUY    | STRONG BUY  |
| ≥75% BUY    | BUY         |
| 100% SELL   | STRONG SELL |
| ≥75% SELL   | SELL        |
| Otherwise   | NEUTRAL     |

## Adding More Pairs

Edit the `MARKETS` dict in `main.py`:

```python
MARKETS["crypto"]["pairs"].append("SOLUSDT")
```

## Notes

- Uses `tradingview-ta` (unofficial scraper) — requires internet access to TradingView
- Scans are parallelized with `ThreadPoolExecutor` for speed
- Typical scan of 20 pairs across 8 timeframes takes ~5–10 seconds
