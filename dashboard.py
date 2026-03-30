"""
dashboard.py — writes a dashboard.html file every 5 seconds
Just open dashboard.html in your browser and refresh manually
OR it auto-refreshes every 20 seconds by itself

Run with: python dashboard.py
Then open: dashboard.html in your browser (double click the file)
"""
import os
import time
import logging
import requests
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("bot.log"),
    ]
)
log = logging.getLogger(__name__)

YES_TOKEN_ID    = os.getenv("YES_TOKEN_ID", "")
INITIAL_CAPITAL = float(os.getenv("INITIAL_CAPITAL", "10.00"))
CLOB            = "https://clob.polymarket.com"
GAMMA           = "https://gamma-api.polymarket.com"

# ── Shared trading state ───────────────────────────────────
capital       = INITIAL_CAPITAL
deploy        = INITIAL_CAPITAL * 0.50
reserve       = INITIAL_CAPITAL * 0.50
positions     = []
trade_history = []
total_pnl     = 0.0
cycles        = 0
status        = "Starting..."
market_title  = "Loading market..."

def get_order_book():
    try:
        resp = requests.get(f"{CLOB}/book", params={"token_id": YES_TOKEN_ID}, timeout=5)
        data = resp.json()
        bids = data.get("bids", [])
        asks = data.get("asks", [])
        if not bids or not asks:
            return {}
        return {
            "best_bid": float(bids[0]["price"]),
            "best_ask": float(asks[0]["price"]),
            "mid":      round((float(bids[0]["price"]) + float(asks[0]["price"])) / 2, 4),
            "spread":   round(float(asks[0]["price"]) - float(bids[0]["price"]), 4),
        }
    except Exception as e:
        log.warning(f"Order book error: {e}")
        return {}

def get_market_title():
    try:
        resp = requests.get(f"{GAMMA}/markets", params={"clob_token_ids": YES_TOKEN_ID}, timeout=5)
        markets = resp.json()
        if markets:
            return markets[0].get("question", "Unknown Market")
        return "Unknown Market"
    except:
        return "Unknown Market"

def paper_buy(book):
    global deploy
    price = book["best_ask"]
    size  = round(deploy / price, 2)
    cost  = round(price * size, 4)
    pos   = {
        "side":        "YES",
        "entry_price": price,
        "size":        size,
        "cost":        cost,
        "time":        datetime.now().strftime("%H:%M:%S"),
    }
    positions.append(pos)
    deploy -= cost
    trade_history.insert(0, {
        "time":   pos["time"],
        "action": "BUY",
        "size":   size,
        "price":  price,
        "pnl":    None,
    })
    log.info(f"  [PAPER BUY]  {size} YES @ {price:.4f}  cost=${cost:.4f}")
    return pos

def paper_sell(pos, current_price, reason):
    global deploy, total_pnl
    proceeds   = current_price * pos["size"]
    pnl        = round(proceeds - pos["cost"], 4)
    deploy    += proceeds
    total_pnl += pnl
    positions.remove(pos)
    trade_history.insert(0, {
        "time":   datetime.now().strftime("%H:%M:%S"),
        "action": "SELL",
        "size":   pos["size"],
        "price":  current_price,
        "pnl":    pnl,
    })
    log.info(f"  [{reason}] sold {pos['size']} YES @ {current_price:.4f}  pnl=${pnl:+.4f}")

def write_dashboard(book):
    """Write the HTML dashboard file."""
    now         = datetime.now().strftime("%H:%M:%S")
    pnl_color   = "#00cc66" if total_pnl >= 0 else "#ff4466"
    pnl_sign    = "+" if total_pnl >= 0 else ""
    total_cap   = round(deploy + sum(p["cost"] for p in positions) + reserve, 2)

    # Build positions rows
    if positions:
        pos_rows = ""
        for p in positions:
            curr   = book.get("best_bid", p["entry_price"])
            upnl   = round((curr - p["entry_price"]) * p["size"], 4)
            color  = "#00cc66" if upnl >= 0 else "#ff4466"
            sign   = "+" if upnl >= 0 else ""
            pos_rows += f"""
            <tr>
                <td>{p['side']}</td>
                <td>{p['entry_price']:.4f}</td>
                <td>{curr:.4f}</td>
                <td>{p['size']}</td>
                <td>${p['cost']:.4f}</td>
                <td style="color:{color}">${sign}{upnl:.4f}</td>
                <td>{p['time']}</td>
            </tr>"""
    else:
        pos_rows = "<tr><td colspan='7' style='text-align:center;color:#444;padding:20px'>No open positions yet</td></tr>"

    # Build history rows
    if trade_history:
        hist_rows = ""
        for t in trade_history[:10]:
            if t["pnl"] is not None:
                pnl_str   = f"${'+' if t['pnl']>=0 else ''}{t['pnl']:.4f}"
                pnl_style = f"color:{'#00cc66' if t['pnl']>=0 else '#ff4466'}"
            else:
                pnl_str   = "—"
                pnl_style = "color:#666"
            action_color = "#00cc66" if t["action"] == "BUY" else "#ff4466"
            hist_rows += f"""
            <tr>
                <td>{t['time']}</td>
                <td style="color:{action_color}">{t['action']}</td>
                <td>{t['size']}</td>
                <td>{t['price']:.4f}</td>
                <td style="{pnl_style}">{pnl_str}</td>
            </tr>"""
    else:
        hist_rows = "<tr><td colspan='5' style='text-align:center;color:#444;padding:20px'>No trades yet</td></tr>"

    html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta http-equiv="refresh" content="20">
<title>Polymarket Dashboard</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; background: #0f0f14; color: #e0e0e0; padding: 24px; }}
  h1 {{ font-size: 20px; font-weight: 600; color: #fff; margin-bottom: 4px; }}
  .market {{ font-size: 13px; color: #888; margin-bottom: 20px; }}
  .status-bar {{ background: #1a1a24; border-radius: 8px; padding: 10px 16px; font-size: 12px; color: #666; margin-bottom: 20px; display: flex; justify-content: space-between; align-items: center; }}
  .dot {{ width: 8px; height: 8px; border-radius: 50%; background: #00cc66; display: inline-block; margin-right: 8px; }}
  .cards {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 20px; }}
  .card {{ background: #1a1a24; border-radius: 10px; padding: 16px 18px; }}
  .card-label {{ font-size: 11px; color: #555; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 8px; }}
  .card-value {{ font-size: 28px; font-weight: 600; }}
  .section {{ background: #1a1a24; border-radius: 10px; padding: 16px 18px; margin-bottom: 16px; }}
  .section-title {{ font-size: 11px; color: #555; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 12px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th {{ text-align: left; color: #444; font-weight: 400; font-size: 11px; padding: 4px 10px; border-bottom: 1px solid #222; text-transform: uppercase; letter-spacing: 0.5px; }}
  td {{ padding: 10px 10px; border-bottom: 1px solid #16161e; }}
  .book-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }}
  .book-item {{ text-align: center; }}
  .book-label {{ font-size: 11px; color: #555; margin-bottom: 4px; }}
  .book-value {{ font-size: 22px; font-weight: 600; }}
  .status-text {{ font-size: 13px; color: #888; }}
</style>
</head>
<body>

<h1>Polymarket Paper Trading</h1>
<p class="market">{market_title}</p>

<div class="status-bar">
  <span><span class="dot"></span>Running · Cycle {cycles} · Auto-refreshes every 20 seconds</span>
  <span>Last update: {now}</span>
</div>

<div class="cards">
  <div class="card">
    <div class="card-label">Total Capital</div>
    <div class="card-value" style="color:#ffffff">${total_cap:.2f}</div>
  </div>
  <div class="card">
    <div class="card-label">Cash Available</div>
    <div class="card-value" style="color:#4488ff">${deploy:.4f}</div>
  </div>
  <div class="card">
    <div class="card-label">Total P&L</div>
    <div class="card-value" style="color:{pnl_color}">${pnl_sign}{total_pnl:.4f}</div>
  </div>
  <div class="card">
    <div class="card-label">Open Positions</div>
    <div class="card-value" style="color:#ffffff">{len(positions)}</div>
  </div>
</div>

<div class="section">
  <div class="section-title">Live Order Book</div>
  <div class="book-grid">
    <div class="book-item">
      <div class="book-label">Best Bid</div>
      <div class="book-value" style="color:#00cc66">{book.get('best_bid', 0):.4f}</div>
    </div>
    <div class="book-item">
      <div class="book-label">Best Ask</div>
      <div class="book-value" style="color:#ff4466">{book.get('best_ask', 0):.4f}</div>
    </div>
    <div class="book-item">
      <div class="book-label">Mid Price</div>
      <div class="book-value" style="color:#ffffff">{book.get('mid', 0):.4f}</div>
    </div>
    <div class="book-item">
      <div class="book-label">Spread</div>
      <div class="book-value" style="color:#ffcc00">{book.get('spread', 0):.4f}</div>
    </div>
  </div>
</div>

<div class="section">
  <div class="section-title">Open Positions</div>
  <table>
    <tr>
      <th>Side</th><th>Entry Price</th><th>Current Price</th>
      <th>Shares</th><th>Cost</th><th>Unrealized P&L</th><th>Time</th>
    </tr>
    {pos_rows}
  </table>
</div>

<div class="section">
  <div class="section-title">Trade History (last 10)</div>
  <table>
    <tr><th>Time</th><th>Action</th><th>Shares</th><th>Price</th><th>P&L</th></tr>
    {hist_rows}
  </table>
</div>

<div class="section">
  <div class="section-title">Bot Status</div>
  <p class="status-text">{status}</p>
</div>

</body>
</html>"""

    with open("dashboard.html", "w") as f:
        f.write(html)

def run():
    global cycles, status, market_title, deploy

    log.info("=" * 50)
    log.info("  Paper Trading Bot + Dashboard")
    log.info(f"  Capital: ${INITIAL_CAPITAL}  |  Mode: PAPER (safe)")
    log.info(f"  Open dashboard.html in your browser!")
    log.info("=" * 50)

    if not YES_TOKEN_ID:
        log.error("YES_TOKEN_ID missing from .env")
        return

    market_title = get_market_title()
    log.info(f"  Market: {market_title}")

    while True:
        cycles += 1
        log.info(f"\n[ Cycle {cycles} — {datetime.now().strftime('%H:%M:%S')} ]")

        book = get_order_book()
        if not book:
            status = "Waiting for order book data..."
            log.warning("No order book — retrying in 10s")
            write_dashboard({})
            time.sleep(10)
            continue

        log.info(f"  Bid={book['best_bid']:.4f}  Ask={book['best_ask']:.4f}  Spread={book['spread']:.4f}")

        if book["spread"] < 0.008:
            status = f"Spread {book['spread']:.4f} too tight — waiting for wider spread"
            log.info(f"  Spread too tight — skipping")
            write_dashboard(book)
            time.sleep(10)
            continue

        if len(positions) == 0 and deploy >= 1.0:
            status = "No positions — entering paper trade..."
            paper_buy(book)
        elif len(positions) > 0:
            for pos in list(positions):
                curr = book["best_bid"]
                upnl = round((curr - pos["entry_price"]) * pos["size"], 4)
                if curr > pos["entry_price"] + 0.005:
                    status = f"Taking profit at {curr:.4f}"
                    paper_sell(pos, curr, "TAKE PROFIT")
                elif curr < pos["entry_price"] - (book["spread"] * 5):
                    status = f"Stop loss triggered at {curr:.4f}"
                    paper_sell(pos, curr, "STOP LOSS")
                else:
                    status = f"Holding position — unrealized P&L ${upnl:+.4f}"
                    log.info(f"  Holding — entry={pos['entry_price']:.4f}  now={curr:.4f}  pnl=${upnl:+.4f}")

        write_dashboard(book)
        time.sleep(10)

if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        log.info(f"\nStopped. Final P&L: ${total_pnl:+.4f} USDC")