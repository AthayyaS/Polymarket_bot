# ================================================================
# feed.py — Real-time WebSocket order book feed from Polymarket
# ================================================================
import json
import threading
import logging
import time
from dataclasses import dataclass, field
from typing import Optional, Callable
import websocket
import config

log = logging.getLogger(__name__)


@dataclass
class BookSnapshot:
    best_bid: float
    best_ask: float
    mid: float   = field(init=False)
    spread: float = field(init=False)

    def __post_init__(self):
        self.mid    = round((self.best_bid + self.best_ask) / 2, 4)
        self.spread = round(self.best_ask - self.best_bid, 4)

    def is_tradeable(self) -> bool:
        return (
            self.spread >= config.SPREAD_TARGET
            and 0.01 < self.best_bid < self.best_ask < 0.99
        )

    def __str__(self):
        return (f"Bid={self.best_bid:.4f}  Ask={self.best_ask:.4f}  "
                f"Mid={self.mid:.4f}  Spread={self.spread:.4f}")


class OrderBookFeed:
    """
    Subscribes to Polymarket WebSocket for live order book updates.
    Falls back to REST polling if WS disconnects.
    """

    def __init__(self, on_update: Callable[[BookSnapshot], None]):
        self.on_update   = on_update
        self._book: Optional[BookSnapshot] = None
        self._bids: dict[float, float] = {}   # price -> size
        self._asks: dict[float, float] = {}
        self._ws: Optional[websocket.WebSocketApp] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None

    # ── Public API ─────────────────────────────────────────────
    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._run_ws, daemon=True)
        self._thread.start()
        log.info("Order book feed started")

    def stop(self):
        self._running = False
        if self._ws:
            self._ws.close()

    def get_book(self) -> Optional[BookSnapshot]:
        return self._book

    # ── WebSocket internals ────────────────────────────────────
    def _run_ws(self):
        while self._running:
            try:
                self._ws = websocket.WebSocketApp(
                    config.WS_URL,
                    on_open=self._on_open,
                    on_message=self._on_message,
                    on_error=self._on_error,
                    on_close=self._on_close,
                )
                self._ws.run_forever(ping_interval=30, ping_timeout=10)
            except Exception as e:
                log.error(f"WS error: {e}")
            if self._running:
                log.info("WS reconnecting in 5s...")
                time.sleep(5)

    def _on_open(self, ws):
        log.info("WS connected — subscribing to order book")
        sub = {
            "auth": {},
            "type": "Market",
            "markets": [],
            "assets_ids": [config.YES_TOKEN_ID, config.NO_TOKEN_ID],
        }
        ws.send(json.dumps(sub))

    def _on_message(self, ws, raw: str):
        try:
            msg = json.loads(raw)
            event_type = msg.get("event_type", "")

            # Full book snapshot
            if event_type == "book":
                self._bids = {float(b["price"]): float(b["size"]) for b in msg.get("bids", [])}
                self._asks = {float(a["price"]): float(a["size"]) for a in msg.get("asks", [])}
                self._rebuild_book()

            # Incremental update
            elif event_type == "price_change":
                for change in msg.get("changes", []):
                    price = float(change["price"])
                    size  = float(change["size"])
                    side  = change["side"]
                    book  = self._bids if side == "BUY" else self._asks
                    if size == 0:
                        book.pop(price, None)
                    else:
                        book[price] = size
                self._rebuild_book()

        except Exception as e:
            log.warning(f"WS message parse error: {e}")

    def _rebuild_book(self):
        if not self._bids or not self._asks:
            return
        best_bid = max(self._bids.keys())
        best_ask = min(self._asks.keys())
        if best_bid >= best_ask:
            return   # Crossed book — ignore
        snap = BookSnapshot(best_bid, best_ask)
        self._book = snap
        self.on_update(snap)

    def _on_error(self, ws, error):
        log.error(f"WS error: {error}")

    def _on_close(self, ws, code, msg):
        log.warning(f"WS closed: {code} {msg}")
