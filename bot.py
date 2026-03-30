"""
bot.py — Simple paper trading starter
Scans markets, simulates trades, logs everything.
No Telegram approval needed yet — auto-approves in paper mode.

Run with: python bot.py
Stop with: Ctrl+C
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

PAPER_TRADING   = os.getenv("PAPER_TRADING", "True") == "True"
INITIAL_CAPITAL = float(os.getenv("INITIAL_CAPITAL", "10.00"))
YES_TOKEN_ID    = os.getenv("YES_TOKEN_ID", "")
NO_TOKEN_ID     = os.getenv("NO_TOKEN_ID", "")
GAMMA           = "https://gamma-api.polymarket.com"
CLOB            = "https://clob.polymarket.com"

capital   = INITIAL_CAPITAL
deploy    = capital * 0.50
reserve   = capital * 0.50
positions = []
total_pnl = 0.0

def get_order_book(token_id: str) -> dict:
    try:
        resp = requests.get(f"{CLOB}/book", params={"token_id": token_id}, timeout=5)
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
        log.warning(f"Order book fetch failed: {e}")
        return {}

def paper_buy(price: float, size: float, side: str):
    global deploy
    cost = price * size
    if cost > deploy:
        size = deploy / price
        cost = deploy
    position = {
        "side":        side,
        "entry_price": price,
        "size":        round(size, 2),
        "cost":        round(cost, 4),
        "time":        datetime.now().strftime("%H:%M:%S"),
    }
    positions.append(position)
    deploy -= cost
    log.info(f"  [PAPER BUY]  {size:.2f} {side} shares @ {price:.4f}  cost=${cost:.4f}")
    return position

def paper_sell(position: dict, current_price: float):
    global deploy, total_pnl
    proceeds  = current_price * position["size"]
    pnl       = proceeds - position["cost"]
    deploy   += proceeds
    total_pnl += pnl
    log.info(f"  [PAPER SELL] {position['size']:.2f} {position['side']} shares @ {current_price:.4f}  pnl=${pnl:+.4f}")
    positions.remove(position)
    return pnl

def print_status(book: dict):
    log.info("─" * 55)
    log.info(f"  Capital:   ${capital:.2f} total  |  ${deploy:.4f} available")
    log.info(f"  Positions: {len(positions)} open")
    log.info(f"  Total PnL: ${total_pnl:+.4f} USDC")
    if book:
        log.info(f"  Market:    Bid={book['best_bid']:.4f}  Ask={book['best_ask']:.4f}  Spread={book['spread']:.4f}")
    log.info("─" * 55)

def run():
    log.info("=" * 55)
    log.info("  Polymarket Paper Trading Bot")
    log.info(f"  Capital: ${INITIAL_CAPITAL}  Deploy: ${deploy}  Reserve: ${reserve}")
    log.info(f"  YES Token: {YES_TOKEN_ID[:16]}...")
    log.info(f"  Mode: PAPER TRADING (fake money — safe)")
    log.info("=" * 55)

    if not YES_TOKEN_ID:
        log.error("YES_TOKEN_ID missing from .env — please add it")
        return

    cycle = 0
    while True:
        cycle += 1
        log.info(f"\n[ Cycle {cycle} — {datetime.now().strftime('%H:%M:%S')} ]")

        book = get_order_book(YES_TOKEN_ID)
        if not book:
            log.warning("Could not fetch order book — retrying in 10s")
            time.sleep(10)
            continue

        log.info(f"  Bid: {book['best_bid']:.4f}  Ask: {book['best_ask']:.4f}  Spread: {book['spread']:.4f}")

        if book["spread"] < 0.008:
            log.info(f"  Spread too tight — skipping this cycle")
            time.sleep(10)
            continue

        if PAPER_TRADING:
            if len(positions) == 0 and deploy >= 1.0:
                log.info("  No open positions — entering paper trade...")
                paper_buy(book["best_ask"], deploy / book["best_ask"], "YES")

            elif len(positions) > 0:
                for pos in list(positions):
                    current_price = book["best_bid"]
                    pnl = (current_price - pos["entry_price"]) * pos["size"]

                    if current_price > pos["entry_price"] + 0.005:
                        log.info(f"  Taking profit...")
                        paper_sell(pos, current_price)
                    elif current_price < pos["entry_price"] - (book["spread"] * 5):
                        log.warning(f"  STOP LOSS triggered")
                        paper_sell(pos, current_price)
                    else:
                        log.info(f"  Holding — entry={pos['entry_price']:.4f}  now={current_price:.4f}  pnl=${pnl:+.4f}")

        if cycle % 5 == 0:
            print_status(book)

        time.sleep(10)

if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        log.info("\nStopped by user (Ctrl+C)")
        log.info(f"Final PnL: ${total_pnl:+.4f} USDC")
        log.info(f"Open positions: {len(positions)}")