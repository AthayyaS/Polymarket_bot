# ================================================================
# fills.py — Polls for order fills and updates Position
# ================================================================
import logging
import threading
import time
from py_clob_client.client import ClobClient
import config
from position import Position

log = logging.getLogger(__name__)


class FillListener:
    """
    Polls the CLOB API every few seconds for filled orders and
    updates the Position tracker accordingly.

    In production, use the WebSocket trade feed for lower latency:
      wss://ws-subscriptions-clob.polymarket.com/ws/user
    """

    def __init__(self, client: ClobClient, position: Position):
        self.client   = client
        self.position = position
        self._seen_fills: set[str] = set()
        self._running = False
        self._thread: threading.Thread | None = None

    def start(self):
        self._running = True
        self._thread  = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        log.info("Fill listener started")

    def stop(self):
        self._running = False

    def _loop(self):
        while self._running:
            try:
                self._poll_fills()
            except Exception as e:
                log.warning(f"Fill poll error: {e}")
            time.sleep(2)

    def _poll_fills(self):
        # Fetch recent trades for our address
        trades = self.client.get_trades(
            params={"maker_address": self._get_address()}
        )
        for trade in (trades or []):
            trade_id = trade.get("id", "")
            if trade_id in self._seen_fills:
                continue
            self._seen_fills.add(trade_id)

            # Determine YES or NO token
            asset_id = trade.get("asset_id", "")
            token    = "YES" if asset_id == config.YES_TOKEN_ID else "NO"
            side     = trade.get("side", "BUY").upper()
            size     = float(trade.get("size", 0))
            price    = float(trade.get("price", 0))

            if size > 0 and price > 0:
                self.position.record_fill(token, side, size, price)

    def _get_address(self) -> str:
        # Derive address from private key
        from eth_account import Account
        return Account.from_key(config.PRIVATE_KEY).address
