"""
scanner.py — Market scanning and selection pipeline

Control layers:
  1. config.py filters  — auto-discard before you see anything
  2. Blocklist/Allowlist — manual permanent overrides
  3. Telegram approval  — human gate before any order fires

Runs every 30 minutes via APScheduler in main.py
"""
import logging
import requests
from datetime import datetime, timezone
from dataclasses import dataclass
from typing import Optional
import config

log = logging.getLogger(__name__)
GAMMA = "https://gamma-api.polymarket.com"


@dataclass
class MarketCandidate:
    slug: str
    title: str
    yes_prob: float          # Current YES probability (0-1)
    volume_24h: float        # USDC
    rewards_daily: float     # USDC/day from liquidity rewards
    spread: float            # Best ask - best bid in cents
    price_range_24h: float   # How many spreads price moved in 24h
    days_to_close: float
    yes_token_id: str
    no_token_id: str

    def score(self) -> float:
        """
        Composite score for ranking candidates.
        Higher = better opportunity.

        Components:
          - Rewards (40%) — primary income source
          - Volume    (30%) — fills happen faster in liquid markets
          - Spread    (20%) — wider spread = more profit per round trip
          - Stability (10%) — reward sideways price (low price_range_24h)
        """
        reward_score  = min(self.rewards_daily / 1000, 1.0) * 0.40
        volume_score  = min(self.volume_24h / 50000, 1.0)  * 0.30
        spread_score  = min(self.spread / 3.0, 1.0)        * 0.20
        stable_score  = max(0, 1 - self.price_range_24h / config.SIDEWAYS_SPREADS) * 0.10
        return round(reward_score + volume_score + spread_score + stable_score, 4)


def fetch_politics_markets() -> list[dict]:
    """Pull all active Politics markets from Gamma API."""
    try:
        resp = requests.get(f"{GAMMA}/markets", params={
            "category": "Politics",
            "active": "true",
            "closed": "false",
            "limit": 200,
            "order": "volume24hr",
            "ascending": "false",
        }, timeout=10)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        log.error(f"Gamma API fetch failed: {e}")
        return []


def get_order_book(token_id: str) -> Optional[dict]:
    """Fetch best bid/ask for a token from CLOB."""
    try:
        resp = requests.get(
            "https://clob.polymarket.com/book",
            params={"token_id": token_id},
            timeout=5
        )
        data = resp.json()
        bids = data.get("bids", [])
        asks = data.get("asks", [])
        if not bids or not asks:
            return None
        return {
            "best_bid": float(bids[0]["price"]),
            "best_ask": float(asks[0]["price"]),
        }
    except Exception:
        return None


def compute_price_range_24h(market: dict) -> float:
    """
    How many spreads did the price move in the last 24h?
    Uses Gamma's price history endpoint.
    Returns float — lower is more sideways.
    """
    slug = market.get("slug", "")
    try:
        resp = requests.get(
            f"{GAMMA}/markets/{slug}/history",
            params={"interval": "1d", "fidelity": 60},
            timeout=5
        )
        prices = [p["p"] for p in resp.json().get("history", [])]
        if len(prices) < 2:
            return 0.0
        price_range = max(prices) - min(prices)
        spread = market.get("spread", 0.01)
        return round(price_range / max(spread, 0.001), 2)
    except Exception:
        return 0.0


def days_until_close(market: dict) -> float:
    end_date_str = market.get("endDate", "")
    if not end_date_str:
        return 999.0
    try:
        end = datetime.fromisoformat(end_date_str.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        return max(0, (end - now).total_seconds() / 86400)
    except Exception:
        return 999.0


# ── Layer 1: Automated filter pipeline ────────────────────────
def passes_auto_filters(market: dict) -> tuple[bool, str]:
    """
    Returns (passes: bool, reason: str).
    All conditions must pass — first failure short-circuits.
    """
    slug     = market.get("slug", "")
    yes_prob = float(market.get("outcomePrices", ["0.5"])[0])
    volume   = float(market.get("volume24hr", 0))
    rewards  = float(market.get("rewardsMinSize", 0)) * 2  # daily estimate
    spread   = float(market.get("spread", 0))
    dtc      = days_until_close(market)
    tokens   = market.get("clobTokenIds", [])

    if len(tokens) < 2:
        return False, "No CLOB token IDs"

    if yes_prob < config.MIN_PROB:
        return False, f"YES prob {yes_prob:.2f} < min {config.MIN_PROB}"

    if yes_prob > config.MAX_PROB:
        return False, f"YES prob {yes_prob:.2f} > max {config.MAX_PROB} (near resolution)"

    if volume < config.MIN_VOLUME_24H:
        return False, f"Volume ${volume:.0f} < min ${config.MIN_VOLUME_24H}"

    if rewards < config.MIN_REWARDS:
        return False, f"Rewards ${rewards:.0f}/day < min ${config.MIN_REWARDS}"

    if dtc < 2:
        return False, f"Resolves in {dtc:.1f} days (< 48h pre-resolution rule)"

    if dtc > config.MAX_DAYS_TO_CLOSE:
        return False, f"Resolves in {dtc:.0f} days (too far out)"

    price_range = compute_price_range_24h(market)
    if price_range > config.SIDEWAYS_SPREADS:
        return False, f"Price moved {price_range:.1f} spreads in 24h (not sideways)"

    return True, "OK"


# ── Layer 2: Blocklist / Allowlist ─────────────────────────────
def check_overrides(slug: str) -> tuple[str, str]:
    """
    Returns ('block', reason) | ('allow', reason) | ('neutral', '')
    Allowlist can bypass auto-filters. Blocklist always wins.
    """
    if slug in config.MARKET_BLOCKLIST:
        return "block", f"In blocklist"
    if slug in config.MARKET_ALLOWLIST:
        return "allow", "In allowlist — auto-filter bypassed"
    return "neutral", ""


# ── Main scan function ─────────────────────────────────────────
def scan_markets() -> list[MarketCandidate]:
    """
    Run the full pipeline. Returns ranked list of candidates
    ready for AI analysis and Telegram approval (Layer 3).
    """
    log.info("Starting market scan...")
    raw_markets = fetch_politics_markets()
    log.info(f"Fetched {len(raw_markets)} Politics markets")

    candidates = []

    for market in raw_markets:
        slug = market.get("slug", "")

        # Layer 2 — check overrides first
        override, reason = check_overrides(slug)
        if override == "block":
            log.debug(f"BLOCKED {slug}: {reason}")
            continue

        if override == "neutral":
            # Layer 1 — auto filters
            passes, reason = passes_auto_filters(market)
            if not passes:
                log.debug(f"FILTERED {slug}: {reason}")
                continue

        # Build candidate object
        tokens   = market.get("clobTokenIds", ["", ""])
        yes_prob = float(market.get("outcomePrices", ["0.5"])[0])
        book     = get_order_book(tokens[0])
        spread   = (book["best_ask"] - book["best_bid"] if book else
                    float(market.get("spread", 0.01)))

        candidate = MarketCandidate(
            slug=slug,
            title=market.get("question", slug),
            yes_prob=yes_prob,
            volume_24h=float(market.get("volume24hr", 0)),
            rewards_daily=float(market.get("rewardsMinSize", 0)) * 2,
            spread=spread,
            price_range_24h=compute_price_range_24h(market),
            days_to_close=days_until_close(market),
            yes_token_id=tokens[0],
            no_token_id=tokens[1] if len(tokens) > 1 else "",
        )
        candidates.append(candidate)
        log.info(f"CANDIDATE: {slug} | prob={yes_prob:.2f} | "
                 f"score={candidate.score():.3f} | spread={spread:.3f}")

    # Sort by composite score — best opportunity first
    candidates.sort(key=lambda c: c.score(), reverse=True)
    log.info(f"Scan complete: {len(candidates)} candidates found")
    return candidates[:10]  # Top 10 only — send to AI analyzer
