# ================================================================
# engine.py — Quote computation, order management, rebalancing
# ================================================================
import logging
import time
from typing import Optional
from py_clob_client.client import ClobClient
from py_clob_client.clob_types import OrderArgs, Side

import config
from position import Position
from feed import BookSnapshot

log = logging.getLogger(__name__)


class QuoteEngine:
    """
    Core delta-neutral logic:

    Every cycle:
      1. Cancel previous quotes
      2. Compute new bid/ask skewed by current delta
      3. Place fresh BID and ASK on YES token
      4. If delta breached, hedge immediately

    Delta skew formula:
      skew = delta * SKEW_PER_SHARE
      our_bid = mid - half_spread - skew
      our_ask = mid + half_spread - skew

    When delta > 0 (long YES):  skew > 0 → both quotes shift DOWN
      → Our ask becomes cheaper → attracts YES sellers → reduces long
      → Our bid becomes lower   → discourages YES buyers

    When delta < 0 (short YES): skew < 0 → both quotes shift UP
      → Our bid becomes higher  → attracts YES buyers → reduces short
    """

    def __init__(self, client: ClobClient, position: Position):
        self.client   = client
        self.position = position
        self.active_orders: dict[str, str] = {}  # label -> order_id
        self._last_quote_time = 0.0

    # ── Quote computation ──────────────────────────────────────
    def compute_quotes(self, book: BookSnapshot) -> tuple[float, float]:
        skew      = self.position.delta * config.SKEW_PER_SHARE
        half      = max(config.HALF_SPREAD, book.spread * 0.45)

        our_bid   = book.mid - half - skew
        our_ask   = book.mid + half - skew

        our_bid   = round(max(0.01, min(0.97, our_bid)), 3)
        our_ask   = round(max(0.02, min(0.98, our_ask)), 3)

        if our_ask - our_bid < 0.005:
            our_ask = our_bid + 0.005   # Enforce minimum spread

        return our_bid, our_ask

    # ── Order management ───────────────────────────────────────
    def cancel_all(self):
        if not self.active_orders:
            return
        ids = list(self.active_orders.values())
        try:
            self.client.cancel_orders(ids)
            log.info(f"Cancelled {len(ids)} orders")
        except Exception as e:
            # Try one-by-one fallback
            log.warning(f"Bulk cancel failed ({e}), trying individually...")
            for label, oid in list(self.active_orders.items()):
                try:
                    self.client.cancel(oid)
                except Exception as e2:
                    log.warning(f"Could not cancel {label}/{oid}: {e2}")
        self.active_orders.clear()

    def place_quotes(self, our_bid: float, our_ask: float) -> bool:
        """
        Post BID and ASK. Returns True if both placed successfully.
        Skips if position limits reached.
        """
        placed = 0

        # ── BID (buy YES) ─────────────────────────────────────
        if self.position.yes_shares < config.MAX_POSITION:
            try:
                resp = self.client.create_and_post_order(OrderArgs(
                    token_id=config.YES_TOKEN_ID,
                    price=our_bid,
                    size=config.ORDER_SIZE,
                    side=Side.BUY,
                ))
                oid = resp.get("orderID") or resp.get("id", "")
                self.active_orders["YES_BID"] = oid
                log.info(f"  BID  {config.ORDER_SIZE} YES @ {our_bid:.3f}  id={oid[:8]}")
                placed += 1
            except Exception as e:
                log.error(f"BID failed: {e}")
        else:
            log.warning("YES position at max — skipping BID")

        # Small delay to avoid rate limits
        time.sleep(0.05)

        # ── ASK (sell YES) ────────────────────────────────────
        if self.position.yes_shares > 0 or True:   # Can also short via SELL
            try:
                resp = self.client.create_and_post_order(OrderArgs(
                    token_id=config.YES_TOKEN_ID,
                    price=our_ask,
                    size=config.ORDER_SIZE,
                    side=Side.SELL,
                ))
                oid = resp.get("orderID") or resp.get("id", "")
                self.active_orders["YES_ASK"] = oid
                log.info(f"  ASK  {config.ORDER_SIZE} YES @ {our_ask:.3f}  id={oid[:8]}")
                placed += 1
            except Exception as e:
                log.error(f"ASK failed: {e}")

        return placed == 2

    # ── Rebalancing ────────────────────────────────────────────
    def rebalance(self, book: BookSnapshot):
        """
        Hedge delta breach with a market-aggressing order.
        We cross the spread intentionally to restore neutrality fast.
        """
        delta = self.position.delta
        if abs(delta) <= config.DELTA_LIMIT:
            return

        hedge_size = int(abs(delta))
        log.warning(f"REBALANCE: delta={delta:+.1f}, hedging {hedge_size} shares")

        if delta > 0:
            # Too long YES → sell YES at best available bid (aggressive)
            hedge_price = round(book.best_bid - 0.001, 3)
            side = Side.SELL
            log.info(f"  Selling {hedge_size} YES @ {hedge_price:.3f} to reduce delta")
        else:
            # Too short YES → buy YES at best ask
            hedge_price = round(book.best_ask + 0.001, 3)
            side = Side.BUY
            log.info(f"  Buying {hedge_size} YES @ {hedge_price:.3f} to increase delta")

        try:
            resp = self.client.create_and_post_order(OrderArgs(
                token_id=config.YES_TOKEN_ID,
                price=hedge_price,
                size=hedge_size,
                side=side,
            ))
            log.info(f"  Hedge order placed: {resp.get('orderID', '')[:8]}")
        except Exception as e:
            log.error(f"Hedge order failed: {e}")

    # ── Full cycle ─────────────────────────────────────────────
    def run_cycle(self, book: BookSnapshot):
        """One complete quote refresh cycle."""
        now = time.time()

        log.info(f"Book: {book}")
        log.info(f"Pos:  {self.position.summary()}")

        if not book.is_tradeable():
            log.info(f"Spread {book.spread:.4f} < min {config.SPREAD_TARGET} — not quoting")
            self.cancel_all()
            return

        self.cancel_all()
        our_bid, our_ask = self.compute_quotes(book)
        log.info(f"Quoting: {our_bid:.3f} / {our_ask:.3f}  (skew={self.position.delta * config.SKEW_PER_SHARE:+.4f})")
        self.place_quotes(our_bid, our_ask)
        self.rebalance(book)

        self._last_quote_time = now
