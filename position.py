# ================================================================
# position.py — Tracks fills, delta, PnL, and risk limits
# ================================================================
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import List
import config

log = logging.getLogger(__name__)


@dataclass
class Fill:
    timestamp: str
    token: str        # "YES" or "NO"
    side: str         # "BUY" or "SELL"
    size: float
    price: float

    @property
    def notional(self) -> float:
        return self.size * self.price


@dataclass
class Position:
    yes_shares: float = 0.0
    no_shares: float  = 0.0
    yes_cost: float   = 0.0   # Total USDC spent buying YES
    no_cost: float    = 0.0
    realized_pnl: float = 0.0
    fills: List[Fill] = field(default_factory=list)
    start_time: str   = field(default_factory=lambda: datetime.utcnow().isoformat())

    # ── Delta ──────────────────────────────────────────────────
    @property
    def delta(self) -> float:
        """Net directional exposure in shares (YES perspective)."""
        return self.yes_shares - self.no_shares

    @property
    def is_delta_neutral(self) -> bool:
        return abs(self.delta) <= config.DELTA_LIMIT

    # ── PnL ────────────────────────────────────────────────────
    def unrealized_pnl(self, yes_mid: float, no_mid: float) -> float:
        """Mark-to-market PnL on open positions."""
        yes_mtm = self.yes_shares * yes_mid - self.yes_cost
        no_mtm  = self.no_shares  * no_mid  - self.no_cost
        return yes_mtm + no_mtm

    def total_pnl(self, yes_mid: float, no_mid: float) -> float:
        return self.realized_pnl + self.unrealized_pnl(yes_mid, no_mid)

    # ── Risk check ─────────────────────────────────────────────
    def breaches_risk_limit(self, yes_mid: float, no_mid: float) -> bool:
        loss = self.total_pnl(yes_mid, no_mid)
        if loss < -config.MAX_DAILY_LOSS:
            log.error(f"RISK LIMIT: Loss {loss:.4f} USDC exceeds max {config.MAX_DAILY_LOSS}")
            return True
        if self.yes_shares > config.MAX_POSITION:
            log.error(f"RISK LIMIT: YES position {self.yes_shares} exceeds max {config.MAX_POSITION}")
            return True
        if self.no_shares > config.MAX_POSITION:
            log.error(f"RISK LIMIT: NO position {self.no_shares} exceeds max {config.MAX_POSITION}")
            return True
        return False

    # ── Fill processing ────────────────────────────────────────
    def record_fill(self, token: str, side: str, size: float, price: float):
        fill = Fill(
            timestamp=datetime.utcnow().isoformat(),
            token=token,
            side=side,
            size=size,
            price=price,
        )
        self.fills.append(fill)

        if token == "YES":
            if side == "BUY":
                self.yes_shares += size
                self.yes_cost   += fill.notional
            else:  # SELL
                avg_cost = self.yes_cost / self.yes_shares if self.yes_shares else 0
                self.realized_pnl += (price - avg_cost) * size
                self.yes_shares   -= size
                self.yes_cost     -= avg_cost * size
        else:  # NO
            if side == "BUY":
                self.no_shares += size
                self.no_cost   += fill.notional
            else:  # SELL
                avg_cost = self.no_cost / self.no_shares if self.no_shares else 0
                self.realized_pnl += (price - avg_cost) * size
                self.no_shares    -= size
                self.no_cost      -= avg_cost * size

        log.info(f"FILL: {side} {size} {token} @ {price:.4f} | Delta={self.delta:+.1f} | PnL={self.realized_pnl:.4f}")

    # ── Summary ────────────────────────────────────────────────
    def summary(self) -> str:
        return (
            f"YES={self.yes_shares:.1f}sh  NO={self.no_shares:.1f}sh  "
            f"Delta={self.delta:+.1f}  RealizedPnL={self.realized_pnl:.4f} USDC  "
            f"Fills={len(self.fills)}"
        )
