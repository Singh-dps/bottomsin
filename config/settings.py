"""
BottomSin — Configuration & Settings
All thresholds, API keys, weights, and system parameters.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ─────────────────────────────────────────────
# Paths
# ─────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "storage" / "db_files"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "bottomsin.db"

# ─────────────────────────────────────────────
# API Keys (from .env)
# ─────────────────────────────────────────────
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
REDDIT_CLIENT_ID = os.getenv("REDDIT_CLIENT_ID", "")
REDDIT_CLIENT_SECRET = os.getenv("REDDIT_CLIENT_SECRET", "")
FYERS_APP_ID = os.getenv("FYERS_APP_ID", "")
FYERS_SECRET_ID = os.getenv("FYERS_SECRET_ID", "")

# ─────────────────────────────────────────────
# Market Config
# ─────────────────────────────────────────────
NIFTY50_SYMBOL = "^NSEI"
NIFTY500_SYMBOL = "^CRSLDX"  # Nifty 500
INDIA_VIX_SYMBOL = "^INDIAVIX"
BANK_NIFTY_SYMBOL = "^NSEBANK"

# Index constituents — top holdings for breadth analysis
NIFTY50_TICKER = "NIFTY 50"

# ─────────────────────────────────────────────
# Crash Detection Thresholds (Phase 0 — Bottom)
# Need 3 out of 5 to confirm crash
# ─────────────────────────────────────────────
CRASH_DETECTION = {
    "drawdown_threshold": -0.10,       # -10% from 52-week high
    "drawdown_lookback_days": 30,      # Within 30 trading days
    "vix_absolute_threshold": 25,      # India VIX > 25
    "vix_relative_spike": 1.50,        # VIX > 1.5x its 20-day average
    "consecutive_red_days": 5,         # 5 out of 7 sessions red
    "consecutive_red_window": 7,       # Window to check red days
    "breadth_collapse_pct": 0.80,      # >80% of stocks below 200 DMA
    "fii_selling_threshold": -5000,    # ₹-5000 Cr net in 5 days
    "fii_selling_lookback": 5,         # Days to sum FII flows
    "min_criteria_for_crash": 3,       # Minimum criteria to trigger
}

# ─────────────────────────────────────────────
# Top Detection Thresholds
# Need 3 out of 6 to confirm overheated market
# ─────────────────────────────────────────────
TOP_DETECTION = {
    # Technical
    "rsi_overbought": 75,              # RSI(14) > 75
    "rsi_extreme": 80,                 # RSI(14) > 80 = extreme greed
    "vix_complacency": 12,             # VIX < 12 = extreme complacency
    "vix_complacency_relative": 0.60,  # VIX < 0.6x 20-day avg
    "consecutive_green_days": 5,       # 5 of 7 sessions green
    "consecutive_green_window": 7,
    "breadth_euphoria_pct": 0.85,      # >85% of stocks ABOVE 200 DMA
    "price_above_upper_bb_pct": 0.70,  # >70% of stocks above upper BB

    # Fundamental
    "pe_overvalued": 26,               # Nifty P/E > 26 = expensive
    "pe_extreme": 30,                  # Nifty P/E > 30 = bubble territory
    "pb_overvalued": 4.5,
    "dividend_yield_low": 0.9,         # Dividend yield < 0.9% = expensive
    "buffett_ratio_expensive": 1.10,   # Market Cap/GDP > 110%

    # Flow
    "fii_buying_frenzy": 5000,         # FII net buy > ₹5,000 Cr in 5 days
    "retail_frenzy_demat": True,       # Placeholder: demat account surge

    # Sentiment
    "greed_keywords_threshold": 15,    # Min greed keyword matches in news

    "min_criteria_for_top": 3,         # Minimum criteria to trigger
}

# ─────────────────────────────────────────────
# Breakdown Detection Thresholds
# Early warning before crash materializes
# ─────────────────────────────────────────────
BREAKDOWN_DETECTION = {
    # Moving Average Death Crosses
    "ema_short": 50,                   # 50 EMA
    "ema_long": 200,                   # 200 EMA — 50 crossing below 200 = death cross
    "ema_20_50_cross": True,           # Also watch 20 EMA crossing below 50

    # Support Breaks
    "support_break_pct": 0.02,         # Price closing >2% below key support
    "key_support_lookback": 60,        # Look back 60 days for swing lows

    # Volume Confirmation
    "breakdown_volume_mult": 2.0,      # Volume > 2x avg on breakdown day

    # Sector Rotation Warning
    "defensive_outperform_days": 10,   # Defensives outperforming cyclicals for 10+ days

    # Institutional Behavior
    "fii_selling_acceleration": 1.5,   # FII selling pace 1.5x vs prior week
    "smart_money_exit_days": 5,        # Consecutive days of institutional selling

    # Global Contagion
    "global_indices_red_pct": 0.70,    # >70% of global indices red = risk-off

    "min_criteria_for_breakdown": 3,
}

# ─────────────────────────────────────────────
# Black Swan Detection
# Sudden, catastrophic, unexpected events
# ─────────────────────────────────────────────
BLACK_SWAN_DETECTION = {
    # Intraday Circuit Breakers
    "circuit_breaker_pct": -0.05,      # -5% intraday = lower circuit territory
    "upper_circuit_pct": 0.05,         # +5% intraday (positive black swan)

    # VIX Explosion
    "vix_black_swan": 35,              # VIX > 35 = extreme panic
    "vix_spike_pct": 0.40,             # VIX jumps 40%+ in a single day

    # Volume Anomaly
    "volume_black_swan_mult": 5.0,     # Volume > 5x 20-day avg

    # Gap Down
    "gap_down_pct": -0.03,             # Opens 3%+ below previous close
    "gap_up_pct": 0.03,                # Opens 3%+ above previous close

    # Currency Shock
    "inr_usd_spike_pct": 0.02,         # INR depreciates 2%+ in a day

    # Global Contagion
    "us_market_crash_pct": -0.04,      # S&P 500 falls 4%+ (our trigger)
    "china_crash_pct": -0.05,          # Shanghai composite -5%

    # Severity Levels
    "severity_moderate": 60,           # Score 60-79
    "severity_high": 80,               # Score 80-89
    "severity_critical": 90,           # Score 90-100
}

# Global indices for contagion tracking (legacy — use GLOBAL_INDICES_FULL)
GLOBAL_INDICES = {
    "sp500": "^GSPC",
    "nasdaq": "^IXIC",
    "dow": "^DJI",
    "shanghai": "000001.SS",
    "hang_seng": "^HSI",
    "nikkei": "^N225",
    "ftse": "^FTSE",
    "dax": "^GDAXI",
}

# Full global indices config with metadata for the Global Intelligence Layer
GLOBAL_INDICES_FULL = {
    # US Markets — highest weight, overnight lead for India
    "sp500": {
        "name": "S&P 500", "symbol": "^GSPC", "region": "US",
        "weight": 3.0, "tz": "America/New_York",
    },
    "nasdaq": {
        "name": "Nasdaq", "symbol": "^IXIC", "region": "US",
        "weight": 2.5, "tz": "America/New_York",
    },
    "dow": {
        "name": "Dow Jones", "symbol": "^DJI", "region": "US",
        "weight": 2.0, "tz": "America/New_York",
    },
    "us_vix": {
        "name": "CBOE VIX", "symbol": "^VIX", "region": "US",
        "weight": 2.0, "tz": "America/New_York",
    },

    # Asia — same-day lead for India
    "nikkei": {
        "name": "Nikkei 225", "symbol": "^N225", "region": "Asia",
        "weight": 2.0, "tz": "Asia/Tokyo",
    },
    "shanghai": {
        "name": "Shanghai Comp", "symbol": "000001.SS", "region": "Asia",
        "weight": 1.5, "tz": "Asia/Shanghai",
    },
    "hang_seng": {
        "name": "Hang Seng", "symbol": "^HSI", "region": "Asia",
        "weight": 1.5, "tz": "Asia/Hong_Kong",
    },
    "kospi": {
        "name": "KOSPI", "symbol": "^KS11", "region": "Asia",
        "weight": 1.0, "tz": "Asia/Seoul",
    },
    "sti": {
        "name": "STI", "symbol": "^STI", "region": "Asia",
        "weight": 0.5, "tz": "Asia/Singapore",
    },

    # Europe — concurrent with India afternoon
    "ftse": {
        "name": "FTSE 100", "symbol": "^FTSE", "region": "Europe",
        "weight": 1.5, "tz": "Europe/London",
    },
    "dax": {
        "name": "DAX", "symbol": "^GDAXI", "region": "Europe",
        "weight": 1.5, "tz": "Europe/Berlin",
    },

    # Macro indicators
    "us_10y": {
        "name": "US 10Y Yield", "symbol": "^TNX", "region": "Macro",
        "weight": 1.5, "tz": "America/New_York",
    },
    "dxy": {
        "name": "Dollar Index", "symbol": "DX-Y.NYB", "region": "Macro",
        "weight": 1.5, "tz": "America/New_York",
    },
}

# Per-region weights for the contagion score
GLOBAL_WEIGHTS = {
    "US": 3.0,       # US has outsized influence on India
    "Asia": 2.0,     # Same-day lead for Indian open
    "Europe": 1.0,   # Concurrent, less direct impact
    "Macro": 1.5,    # DXY and 10Y are indirect but powerful
}

# Global-specific thresholds
GLOBAL_THRESHOLDS = {
    "us_futures_crash_pct": -0.02,     # S&P/Nasdaq close < -2% → expect India gap-down
    "dxy_spike_pct": 0.01,             # DXY up >1% in a day → EM capital flight risk
    "us_10y_spike_pct": 0.03,          # US 10Y yield spikes >3% in a day → risk-off
    "global_euphoria_green_pct": 0.80, # >80% of global indices green = risk-on overstretch
    "global_euphoria_vix_low": 15,     # US VIX < 15 during euphoria check
    "contagion_critical": 70,          # Contagion score thresholds
    "contagion_high": 50,
    "contagion_moderate": 30,
}

# ─────────────────────────────────────────────
# Commodities Intelligence
# Key commodities that impact Indian markets
# ─────────────────────────────────────────────
COMMODITIES = {
    # Energy — India is a net oil importer; crude spike = bearish for India
    "crude_oil": {
        "name": "Crude Oil (WTI)", "symbol": "CL=F", "category": "Energy",
        "weight": 3.0, "india_impact": "negative",  # Oil up = bad for India
    },
    "brent": {
        "name": "Brent Crude", "symbol": "BZ=F", "category": "Energy",
        "weight": 2.5, "india_impact": "negative",
    },
    "natural_gas": {
        "name": "Natural Gas", "symbol": "NG=F", "category": "Energy",
        "weight": 1.5, "india_impact": "negative",
    },

    # Precious Metals — Gold surging = risk-off / flight to safety
    "gold": {
        "name": "Gold", "symbol": "GC=F", "category": "Precious Metals",
        "weight": 2.5, "india_impact": "mixed",  # Risk-off signal but India is big buyer
    },
    "silver": {
        "name": "Silver", "symbol": "SI=F", "category": "Precious Metals",
        "weight": 1.5, "india_impact": "mixed",
    },

    # Industrial Metals — Copper falling = global slowdown signal
    "copper": {
        "name": "Copper", "symbol": "HG=F", "category": "Industrial Metals",
        "weight": 2.0, "india_impact": "positive",  # Copper up = growth signal
    },
    "platinum": {
        "name": "Platinum", "symbol": "PL=F", "category": "Industrial Metals",
        "weight": 1.0, "india_impact": "positive",
    },
}

# Commodity-specific alert thresholds
COMMODITY_THRESHOLDS = {
    "crude_spike_pct": 0.05,           # Crude +5% in a day = India bearish signal
    "crude_crash_pct": -0.05,          # Crude -5% in a day = India tailwind
    "gold_surge_pct": 0.03,            # Gold +3% = flight-to-safety signal
    "gold_crash_pct": -0.03,           # Gold -3% = risk-on (equities bullish)
    "copper_crash_pct": -0.04,         # Copper -4% = global slowdown warning
    "energy_spike_count": 2,           # 2+ energy commodities spiking = oil shock
}

# INR/USD tracking
INR_USD_SYMBOL = "INR=X"

# ─────────────────────────────────────────────
# Technical Engine Weights (Phase 1)
# Must sum to 1.0
# ─────────────────────────────────────────────
TECHNICAL_WEIGHTS = {
    "rsi": 0.12,
    "macd_divergence": 0.10,
    "bollinger_bands": 0.08,
    "india_vix": 0.15,
    "volume_climax": 0.12,
    "market_breadth": 0.10,
    "advance_decline": 0.08,
    "put_call_ratio": 0.10,
    "delivery_pct": 0.08,
    "supertrend": 0.07,
}

# Technical Indicator Parameters
TECHNICAL_PARAMS = {
    "rsi_period": 14,
    "rsi_oversold": 30,
    "rsi_extreme_oversold": 25,
    "macd_fast": 12,
    "macd_slow": 26,
    "macd_signal": 9,
    "bb_period": 20,
    "bb_std": 2,
    "supertrend_period": 10,
    "supertrend_multiplier": 3.0,
    "volume_climax_multiplier": 3.0,  # Volume > 3x 20-day avg
    "volume_avg_period": 20,
    "breadth_dma_period": 200,
    "breadth_extreme_low": 0.15,      # <15% above 50 DMA = extreme
    "pcr_extreme_fear": 1.5,
    "delivery_pct_threshold": 60,     # >60% delivery on red days
}

# ─────────────────────────────────────────────
# Fundamental Engine Weights (Phase 2)
# Must sum to 1.0
# ─────────────────────────────────────────────
FUNDAMENTAL_WEIGHTS = {
    "nifty_pe": 0.20,
    "nifty_pb": 0.15,
    "dividend_yield": 0.10,
    "earnings_vs_bond": 0.15,
    "fii_dii_dynamics": 0.15,
    "sip_flows": 0.05,
    "earnings_revisions": 0.10,
    "buffett_indicator": 0.10,
}

FUNDAMENTAL_THRESHOLDS = {
    "pe_undervalued": 18,      # Nifty P/E below this = cheap
    "pe_historical_avg": 22,
    "pb_undervalued": 2.5,
    "pb_historical_avg": 3.5,
    "dividend_yield_high": 2.0,  # % — above this = attractive
    "dividend_yield_avg": 1.4,
    "buffett_ratio_cheap": 0.80,  # Market Cap/GDP < 80%
    "buffett_ratio_avg": 0.90,
}

# ─────────────────────────────────────────────
# Sentiment Engine Weights (Phase 3)
# Must sum to 1.0
# ─────────────────────────────────────────────
SENTIMENT_WEIGHTS = {
    "news_sentiment": 0.25,
    "social_media_fear": 0.25,
    "google_trends": 0.15,
    "youtube_panic": 0.10,
    "fii_selling_pace": 0.15,
    "mf_redemptions": 0.10,
}

# ─────────────────────────────────────────────
# Composite Score Weights
# ─────────────────────────────────────────────
COMPOSITE_WEIGHTS = {
    "technical": 0.40,
    "fundamental": 0.35,
    "sentiment": 0.25,
}

# Confidence Multipliers
CONSENSUS_BOOST = 1.15       # All 3 engines > 60
DIVERGENCE_PENALTY = 0.85    # Any engine < 20

# ─────────────────────────────────────────────
# Signal Thresholds
# ─────────────────────────────────────────────
SIGNAL_THRESHOLDS = {
    "no_signal": 30,
    "watch": 50,       # 30-50
    "prepare": 70,     # 50-70 → deploy 25%
    "scale_in": 85,    # 70-85 → deploy 50%
    "full_deploy": 100, # 85-100 → full send
}

# ─────────────────────────────────────────────
# Scheduler
# ─────────────────────────────────────────────
MONITORING_INTERVAL_MINUTES = 60    # Check every hour in normal mode
CRASH_INTERVAL_MINUTES = 15         # Check every 15 min during crash
MARKET_OPEN_HOUR = 9
MARKET_OPEN_MINUTE = 15
MARKET_CLOSE_HOUR = 15
MARKET_CLOSE_MINUTE = 30

# ─────────────────────────────────────────────
# News Sources
# ─────────────────────────────────────────────
NEWS_RSS_FEEDS = {
    "moneycontrol": "https://www.moneycontrol.com/rss/marketreports.xml",
    "economic_times": "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    "livemint": "https://www.livemint.com/rss/markets",
    "business_standard": "https://www.business-standard.com/rss/markets-104.rss",
}

# Search terms for Google Trends
GOOGLE_TRENDS_KEYWORDS = [
    "stock market crash india",
    "nifty crash",
    "should I sell stocks",
    "market bottom india",
    "recession india",
]

# Greed/Top detection Google Trends keywords
GOOGLE_TRENDS_GREED_KEYWORDS = [
    "best stocks to buy india",
    "nifty all time high",
    "how to invest in stocks",
    "demat account open",
    "multibagger stocks",
]

# ─────────────────────────────────────────────
# Black Swan Event Keywords (for news scanning)
# ─────────────────────────────────────────────
BLACK_SWAN_KEYWORDS = {
    # Geopolitical (weight 5)
    "war": 5, "nuclear": 5, "invasion": 5, "military strike": 5,
    "terrorist attack": 5, "coup": 5, "martial law": 5,
    "border conflict": 4, "airstrikes": 4, "surgical strike": 4,

    # Financial System (weight 5)
    "bank collapse": 5, "lehman moment": 5, "default": 4,
    "debt crisis": 4, "currency crisis": 5, "banking crisis": 5,
    "contagion": 4, "liquidity crisis": 5, "credit freeze": 5,
    "shadow banking": 3, "nbfc crisis": 4, "il&fs": 4,

    # Pandemic / Health (weight 4)
    "pandemic": 4, "lockdown": 4, "quarantine": 3,
    "new variant": 3, "global health emergency": 5,

    # Natural Disaster (weight 3)
    "earthquake": 3, "tsunami": 3, "cyclone": 2,
    "flood": 2, "drought": 2,

    # Political Shock (weight 3)
    "demonetization": 4, "emergency declared": 4,
    "government collapse": 4, "election shock": 3,
    "policy reversal": 3, "capital controls": 4,

    # RBI / Regulatory Shock
    "rbi emergency": 4, "rate hike surprise": 3,
    "sebi ban": 3, "regulatory crackdown": 3,
}

# Top/Euphoria keywords for sentiment
EUPHORIA_KEYWORDS = {
    # Extreme greed (weight 3)
    "all time high": 3, "record high": 3, "to the moon": 3,
    "unstoppable": 3, "bull run": 3, "never sell": 3,
    "easy money": 3, "everyone is buying": 3, "fomo": 3,
    "generational wealth": 3, "rocket": 3,

    # Moderate greed (weight 2)
    "rally": 2, "surge": 2, "soar": 2, "boom": 2,
    "breakout": 2, "momentum": 2, "bullish": 2,
    "outperform": 2, "new high": 2, "buying opportunity": 2,

    # Retail frenzy (weight 2)
    "ipo frenzy": 2, "demat accounts": 2, "retail investors": 2,
    "stock tips": 2, "multibagger": 3, "penny stocks": 2,
    "options trading": 2, "f&o turnover": 2,
}

# ─────────────────────────────────────────────
# Signal Modes
# ─────────────────────────────────────────────
SIGNAL_MODES = ["bottom", "top", "breakdown", "black_swan"]
