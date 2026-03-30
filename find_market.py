"""
find_market.py — Find good Polymarket markets with accurate local filtering

How it works:
  - Downloads ALL active markets from Polymarket
  - Filters them locally in Python (accurate keyword matching)
  - Checks live spreads from the order book
  - Shows only markets that pass all our strategy filters

Usage:
    python find_market.py --list              (best markets right now)
    python find_market.py --all               (everything, no filters)
    python find_market.py "bitcoin"           (keyword search + token IDs)
    python find_market.py "fed rate" --show   (keyword search, show all matches)
"""
import sys
import json
import requests
from datetime import datetime, timezone

GAMMA = "https://gamma-api.polymarket.com"
CLOB  = "https://clob.polymarket.com"

# ── Strategy filters ───────────────────────────────────────
MIN_YES_PROB  = 0.10   # At least 10% YES probability
MAX_YES_PROB  = 0.90   # At most 90% YES probability
MAX_SPREAD    = 0.05   # Spread must be under 5 cents
MIN_VOLUME    = 500    # At least $500 traded in 24h
MIN_DAYS_LEFT = 7      # Must resolve at least 7 days from now

def parse_list(value):
    """Safely parse a field that might be string or list."""
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except:
            return []
    return []

def days_until_close(end_date_str: str) -> float:
    if not end_date_str:
        return 0
    try:
        end = datetime.fromisoformat(end_date_str.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        return (end - now).total_seconds() / 86400
    except:
        return 0

def get_spread(token_id: str) -> float:
    """Fetch live bid/ask spread from CLOB order book."""
    if not token_id:
        return 999.0
    try:
        resp = requests.get(
            f"{CLOB}/book",
            params={"token_id": token_id},
            timeout=5
        )
        data = resp.json()
        bids = data.get("bids", [])
        asks = data.get("asks", [])
        if not bids or not asks:
            return 999.0
        bid = float(bids[0]["price"])
        ask = float(asks[0]["price"])
        return round(ask - bid, 4)
    except:
        return 999.0

def fetch_all_markets() -> list:
    """
    Download ALL active markets from Polymarket in batches.
    Does NOT use keyword search — we filter locally instead.
    """
    all_markets = []
    limit       = 100
    offset      = 0

    print("  Downloading markets from Polymarket", end="", flush=True)
    while True:
        try:
            resp = requests.get(f"{GAMMA}/markets", params={
                "active":    "true",
                "closed":    "false",
                "limit":     limit,
                "offset":    offset,
                "order":     "volume24hr",
                "ascending": "false",
            }, timeout=15)
            batch = resp.json()
        except Exception as e:
            print(f"\n  Error fetching markets: {e}")
            break

        if not batch:
            break

        all_markets.extend(batch)
        print(".", end="", flush=True)

        # Stop after 300 markets (3 pages) — enough to find good ones
        if len(batch) < limit or len(all_markets) >= 300:
            break
        offset += limit

    print(f" {len(all_markets)} markets downloaded\n")
    return all_markets

def analyse_market(m: dict, check_spread: bool = True) -> dict:
    """Extract and evaluate all stats for one market."""
    prices    = parse_list(m.get("outcomePrices", ["0.5"]))
    yes_prob  = float(prices[0]) if prices else 0.5
    end_date  = m.get("endDate", "")
    days      = days_until_close(end_date)
    volume    = float(m.get("volume24hr", 0))
    liquidity = float(m.get("liquidity", 0))
    tokens    = parse_list(m.get("clobTokenIds", []))
    yes_id    = tokens[0] if tokens else ""
    no_id     = tokens[1] if len(tokens) > 1 else ""
    category  = m.get("category", m.get("categories", ["—"])[0] if isinstance(m.get("categories"), list) else "—")

    # Live spread check
    spread = get_spread(yes_id) if check_spread else 999.0

    # Build list of issues
    issues = []
    if yes_prob < MIN_YES_PROB:
        issues.append(f"prob too low ({yes_prob*100:.0f}%)")
    elif yes_prob > MAX_YES_PROB:
        issues.append(f"prob too high ({yes_prob*100:.0f}%)")
    if spread > MAX_SPREAD:
        issues.append(f"spread wide ({spread:.3f})")
    if days < MIN_DAYS_LEFT:
        issues.append(f"resolves in {int(days)}d")
    if volume < MIN_VOLUME:
        issues.append(f"low volume (${volume:.0f})")

    return {
        "title":     m.get("question", "N/A"),
        "category":  str(category)[:12],
        "end_date":  end_date[:10] if end_date else "N/A",
        "yes_prob":  yes_prob,
        "spread":    spread,
        "volume":    volume,
        "liquidity": liquidity,
        "days":      days,
        "yes_id":    yes_id,
        "no_id":     no_id,
        "issues":    issues,
        "passes":    len(issues) == 0,
    }

def keyword_matches(market: dict, keyword: str) -> bool:
    """
    Local keyword matching — checks title, category, tags.
    Much more accurate than Gamma API search.
    """
    kw    = keyword.lower()
    title = market.get("question", "").lower()
    cat   = str(market.get("category", "")).lower()
    tags  = " ".join(market.get("tags", [])).lower() if market.get("tags") else ""
    desc  = market.get("description", "").lower()
    return kw in title or kw in cat or kw in tags or kw in desc

def print_market_detail(r: dict):
    """Print full details + token IDs for one market."""
    marker = "✓ [GOOD]" if r["passes"] else "! [CAUTION]"
    print(f"{'─'*65}")
    print(f"{marker}  {r['title']}")
    print(f"  Category:   {r['category']}")
    print(f"  YES Prob:   {r['yes_prob']*100:.0f}%")
    print(f"  Spread:     {r['spread']:.4f}  {'— good' if r['spread'] <= MAX_SPREAD else '— wide'}")
    print(f"  Volume 24h: ${r['volume']:,.0f}")
    print(f"  Liquidity:  ${r['liquidity']:,.0f}")
    print(f"  Resolves:   {r['end_date']}  ({int(r['days'])} days away)")
    if r["issues"]:
        print(f"  Issues:     {', '.join(r['issues'])}")
    print()
    print(f"  YES Token ID: {r['yes_id']}")
    print(f"  NO  Token ID: {r['no_id']}")
    print()
    print(f"  Copy to your .env:")
    print(f"    YES_TOKEN_ID={r['yes_id']}")
    print(f"    NO_TOKEN_ID={r['no_id']}")
    print()

# ── Commands ───────────────────────────────────────────────

def cmd_list(strict=True):
    """Show best markets right now."""
    print("\n" + "="*65)
    print("  Polymarket Market Scanner")
    print("="*65)

    all_markets = fetch_all_markets()

    # Pre-filter without spread check to reduce API calls
    candidates = []
    for m in all_markets:
        prices   = parse_list(m.get("outcomePrices", ["0.5"]))
        yes_prob = float(prices[0]) if prices else 0.5
        days     = days_until_close(m.get("endDate", ""))
        volume   = float(m.get("volume24hr", 0))

        # Quick pre-filter — skip obvious failures
        if days < MIN_DAYS_LEFT and strict:
            continue
        if volume < MIN_VOLUME and strict:
            continue
        if (yes_prob < MIN_YES_PROB or yes_prob > MAX_YES_PROB) and strict:
            continue
        candidates.append(m)

    print(f"  Checking live spreads for {len(candidates)} candidate markets...")
    print(f"  (Skipped {len(all_markets) - len(candidates)} obvious failures)\n")

    results = []
    for i, m in enumerate(candidates):
        print(f"  Checking {i+1}/{len(candidates)}...", end="\r")
        r = analyse_market(m, check_spread=True)
        results.append(r)

    print(" " * 40, end="\r")  # Clear progress line

    good  = sorted([r for r in results if r["passes"]],     key=lambda x: x["volume"], reverse=True)
    other = sorted([r for r in results if not r["passes"]], key=lambda x: x["volume"], reverse=True)

    if good:
        print(f"{'─'*112}")
        print(f"  GOOD MARKETS — {len(good)} found, ready to trade")
        print(f"{'─'*112}")
        print(f"{'#':<3} {'Category':<12} {'YES%':>5}  {'Spread':>7}  {'Vol 24h':>11}  {'Days':>5}  {'Ends':>12}  Title")
        print(f"{'─'*112}")
        for i, r in enumerate(good, 1):
            title = r["title"][:42]
            print(f"{i:<3} {r['category']:<12} {r['yes_prob']*100:>4.0f}%  {r['spread']:>7.4f}  ${r['volume']:>10,.0f}  {int(r['days']):>5}d  {r['end_date']:>12}  {title}")
        print(f"{'─'*112}")
        print(f"\nTo get token IDs for a market, search by keyword:")
        print(f"  python find_market.py \"keyword from title\"\n")
    else:
        print("  No good markets found right now.\n")
        print("  Reasons:")
        reason_counts = {}
        for r in results:
            for issue in r["issues"]:
                key = issue.split("(")[0].strip()
                reason_counts[key] = reason_counts.get(key, 0) + 1
        for reason, count in sorted(reason_counts.items(), key=lambda x: -x[1]):
            print(f"    • {reason}: {count} markets")
        print()
        print("  This is common on weekends — try again Monday morning.")
        print("  Or run --all to see everything without filters:\n")
        print("    python find_market.py --all\n")

    if not strict and other:
        print(f"\n{'─'*112}")
        print(f"  OTHER MARKETS — {len(other)} total, issues noted")
        print(f"{'─'*112}")
        print(f"{'#':<3} {'Category':<12} {'YES%':>5}  {'Spread':>7}  {'Vol 24h':>11}  {'Days':>5}  Issues")
        print(f"{'─'*112}")
        for i, r in enumerate(other[:25], 1):
            issues = " | ".join(r["issues"])[:35]
            print(f"{i:<3} {r['category']:<12} {r['yes_prob']*100:>4.0f}%  {r['spread']:>7.4f}  ${r['volume']:>10,.0f}  {int(r['days']):>5}d  {issues}")

def cmd_search(keyword: str):
    """Search by keyword locally — accurate matching."""
    print(f"\n  Searching for: '{keyword}'")
    print(f"  Downloading all markets for accurate local search...\n")

    all_markets = fetch_all_markets()

    # Local keyword filter
    matched = [m for m in all_markets if keyword_matches(m, keyword)]

    if not matched:
        print(f"  No markets found matching '{keyword}'")
        print(f"  Try a shorter keyword. Examples:")
        print(f"    python find_market.py \"bitcoin\"")
        print(f"    python find_market.py \"fed\"")
        print(f"    python find_market.py \"trump\"")
        print(f"    python find_market.py \"election\"")
        return

    print(f"  Found {len(matched)} markets matching '{keyword}'")
    print(f"  Checking live spreads...\n")

    results = []
    for m in matched:
        r = analyse_market(m, check_spread=True)
        results.append(r)

    # Show good ones first
    results.sort(key=lambda x: (not x["passes"], -x["volume"]))

    for r in results:
        print_market_detail(r)

    # Summary
    good_count = sum(1 for r in results if r["passes"])
    print(f"  Summary: {good_count} good / {len(results) - good_count} caution out of {len(results)} matches")
    if good_count == 0:
        print(f"  No ideal markets for '{keyword}' right now.")
        print(f"  Check back Monday or try a different keyword.")

if __name__ == "__main__":
    args = sys.argv[1:]

    if not args or args[0] == "--list":
        cmd_list(strict=True)
    elif args[0] == "--all":
        cmd_list(strict=False)
    else:
        # Everything else = keyword search
        keyword = " ".join(a for a in args if not a.startswith("--"))
        cmd_search(keyword)