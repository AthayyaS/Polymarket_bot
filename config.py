# ================================================================
# config.py — All bot settings in one place
# This is the main file you will edit regularly.
# ================================================================
import os
from dotenv import load_dotenv

# Load your .env file automatically
load_dotenv()

# --- Your credentials (loaded from .env — never hardcode these) ---
PRIVATE_KEY    = os.getenv("POLYMARKET_PRIVATE_KEY", "")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT  = os.getenv("TELEGRAM_CHAT_ID", "")
GEMINI_KEY     = os.getenv("GEMINI_API_KEY", "")
YES_TOKEN_ID   = os.getenv("YES_TOKEN_ID", "")
NO_TOKEN_ID    = os.getenv("NO_TOKEN_ID", "")

# --- Polymarket API endpoints (don't change these) ---
CLOB_HOST  = "https://clob.polymarket.com"
GAMMA_HOST = "https://gamma-api.polymarket.com"
CHAIN_ID   = 137  # Polygon network

# ================================================================
# PAPER TRADING — Safe testing mode
# True  = uses fake money, never sends real orders
# False = uses real money (only change when ready!)
# ================================================================
PAPER_TRADING    = os.getenv("PAPER_TRADING", "True") == "True"
INITIAL_CAPITAL  = float(os.getenv("INITIAL_CAPITAL", "10.00"))

# ================================================================
# MARKET SCANNER SETTINGS
# These control which markets the bot considers trading
# ================================================================
CATEGORY          = "Politics"   # Only look at Politics markets
MIN_REWARDS       = 200          # Pool must pay > $200 USDC/day
MIN_VOLUME_24H    = 1000         # Market must have > $1,000 traded today
SIDEWAYS_SPREADS  = 2            # Price must stay within 2 spreads / 24h
MIN_PROB          = 0.30         # Skip markets below 30% YES probability
MAX_PROB          = 0.92         # Skip markets above 92% (too close to resolving)
MAX_DAYS_TO_CLOSE = 30           # Skip markets resolving more than 30 days away

# ================================================================
# MARKETS TO ALWAYS SKIP
# ================================================================
MARKET_BLOCKLIST = []

# ================================================================
# MARKETS TO ALWAYS INCLUDE (bypasses the filters above)
# ================================================================
MARKET_ALLOWLIST = []

# ================================================================
# ORDER SETTINGS
# ================================================================
ORDER_SIZE       = 20      # Shares per order (small while testing)
SPREAD_TARGET    = 0.008   # Minimum spread to bother quoting
HALF_SPREAD      = 0.004   # Our quote sits 0.4 cents each side of mid
REFRESH_SECS     = 20      # How often to refresh quotes (seconds)

# ================================================================
# RISK LIMITS
# ================================================================
DELTA_LIMIT      = 25
MAX_POSITION     = 300
MAX_DAILY_LOSS   = 2.0
SKEW_PER_SHARE   = 0.0003
SOFT_STOP_SPREADS = 2
HARD_STOP_SPREADS = 5

# ================================================================
# LOGGING
# ================================================================
LOG_LEVEL = "INFO"
LOG_FILE  = "bot.log"
