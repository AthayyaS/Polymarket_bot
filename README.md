# Polymarket Delta-Neutral Market Maker

## File Structure
```
polymarket_bot/
├── config.py          # All parameters (edit this)
├── bot.py             # Main entry point — run this
├── engine.py          # Quote logic + delta skew + rebalancing
├── feed.py            # WebSocket real-time order book
├── fills.py           # Fill detection → position updates
├── position.py        # Delta, PnL, risk tracking
├── find_market.py     # Helper: find token IDs
└── polymarket-mm.service  # Run 24/7 on Linux
```

---

## Step 1 — Install dependencies

```bash
pip install py-clob-client websocket-client eth-account requests
```

---

## Step 2 — Find your market's Token IDs

```bash
# Search by keyword
python find_market.py "claude 4.7"

# Or browse top markets
python find_market.py --list-recent
```

Copy the YES and NO token IDs from the output.

---

## Step 3 — Set credentials (NEVER hardcode keys)

Create a `.env` file (add to `.gitignore`!):

```bash
POLYMARKET_PRIVATE_KEY=0xYOUR_POLYGON_WALLET_PRIVATE_KEY
YES_TOKEN_ID=your_yes_token_id_here
NO_TOKEN_ID=your_no_token_id_here
```

Load it before running:
```bash
export $(cat .env | xargs)
```

---

## Step 4 — Tune parameters in config.py

| Parameter | Default | What it does |
|---|---|---|
| `SPREAD_TARGET` | 0.008 | Skip quoting if spread < 0.8¢ |
| `HALF_SPREAD` | 0.004 | Our quote is mid ± 0.4¢ |
| `ORDER_SIZE` | 50 | Shares per order |
| `DELTA_LIMIT` | 25 | Hedge if exposure > 25 shares |
| `MAX_POSITION` | 300 | Hard stop per token |
| `MAX_DAILY_LOSS` | 5.0 | Kill switch if loss > $5 |
| `SKEW_PER_SHARE` | 0.0003 | How aggressively to skew quotes |

Start conservatively: small `ORDER_SIZE` (20-30), tight `DELTA_LIMIT` (15).

---

## Step 5 — Run

```bash
# Foreground (see live logs)
python bot.py

# Background (writes to bot.log)
nohup python bot.py >> bot.log 2>&1 &

# With PM2 (auto-restart)
pm2 start bot.py --interpreter python3 --name polymarket-mm
pm2 logs polymarket-mm
```

---

## Step 6 — Run 24/7 on a server (Linux systemd)

```bash
# Copy service file
sudo cp polymarket-mm.service /etc/systemd/system/

# Edit paths in the service file first, then:
sudo systemctl daemon-reload
sudo systemctl enable polymarket-mm
sudo systemctl start polymarket-mm

# Monitor
sudo journalctl -u polymarket-mm -f
```

---

## How the strategy works

```
Every WebSocket book update:
  ┌─────────────────────────────────────────┐
  │ 1. Risk check → breach? → SHUTDOWN      │
  │ 2. Spread check → too tight? → SKIP     │
  │ 3. Cancel previous quotes               │
  │ 4. Compute bid/ask with delta skew      │
  │      bid = mid - half_spread - skew     │
  │      ask = mid + half_spread - skew     │
  │      skew = delta × SKEW_PER_SHARE      │
  │ 5. Post BID and ASK simultaneously      │
  │ 6. Delta check → breach? → HEDGE        │
  └─────────────────────────────────────────┘

Fill listener (every 2s):
  → Detects filled orders
  → Updates position & PnL
  → Triggers skew adjustment on next cycle
```

---

## Risk warnings

- This is **real money**. Start with `ORDER_SIZE=10` and monitor for hours before scaling.
- Markets near resolution (price < 5¢ or > 95¢) have very wide spreads and high fill risk — consider skipping these.
- Keep `MAX_DAILY_LOSS` low until you understand the behavior.
- Never share your `.env` file or private key.
