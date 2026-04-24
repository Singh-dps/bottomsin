"""
BottomSin — Fyers Market Data Fetcher
Fetches Nifty 50, India VIX, Bank Nifty, and constituent data via Fyers API v3.

Auth flow:
  1. First run → opens browser for Fyers login → saves token to .fyers_token
  2. Subsequent runs → reuses saved token (valid for the trading day)
  3. If token expires → re-authenticates automatically
"""

import os
import sys
import json
import logging
import webbrowser
import time
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

import pandas as pd
import numpy as np

from fyers_apiv3 import fyersModel

from config.settings import BASE_DIR

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────
# Token file for persistence
# ─────────────────────────────────────────────
TOKEN_FILE = BASE_DIR / ".fyers_token"

# ─────────────────────────────────────────────
# Fyers symbols mapping
# ─────────────────────────────────────────────
FYERS_NIFTY50 = "NSE:NIFTY50-INDEX"
FYERS_INDIA_VIX = "NSE:INDIAVIX-INDEX"
FYERS_BANK_NIFTY = "NSE:NIFTYBANK-INDEX"

# Nifty 50 constituents in Fyers format (NSE:SYMBOL-EQ)
FYERS_NIFTY50_CONSTITUENTS = [
    "NSE:RELIANCE-EQ", "NSE:TCS-EQ", "NSE:HDFCBANK-EQ", "NSE:INFY-EQ",
    "NSE:ICICIBANK-EQ", "NSE:HINDUNILVR-EQ", "NSE:ITC-EQ", "NSE:SBIN-EQ",
    "NSE:BHARTIARTL-EQ", "NSE:KOTAKBANK-EQ", "NSE:LT-EQ", "NSE:AXISBANK-EQ",
    "NSE:BAJFINANCE-EQ", "NSE:ASIANPAINT-EQ", "NSE:MARUTI-EQ", "NSE:HCLTECH-EQ",
    "NSE:WIPRO-EQ", "NSE:SUNPHARMA-EQ", "NSE:TITAN-EQ", "NSE:ULTRACEMCO-EQ",
    "NSE:NESTLEIND-EQ", "NSE:TATAMOTORS-EQ", "NSE:TATASTEEL-EQ", "NSE:POWERGRID-EQ",
    "NSE:NTPC-EQ", "NSE:TECHM-EQ", "NSE:ONGC-EQ", "NSE:JSWSTEEL-EQ",
    "NSE:BAJAJFINSV-EQ", "NSE:INDUSINDBK-EQ", "NSE:HINDALCO-EQ", "NSE:M&M-EQ",
    "NSE:DIVISLAB-EQ", "NSE:ADANIENT-EQ", "NSE:ADANIPORTS-EQ", "NSE:DRREDDY-EQ",
    "NSE:CIPLA-EQ", "NSE:GRASIM-EQ", "NSE:APOLLOHOSP-EQ", "NSE:EICHERMOT-EQ",
    "NSE:TATACONSUM-EQ", "NSE:SBILIFE-EQ", "NSE:HDFCLIFE-EQ", "NSE:BPCL-EQ",
    "NSE:BRITANNIA-EQ", "NSE:COALINDIA-EQ", "NSE:BAJAJ-AUTO-EQ", "NSE:HEROMOTOCO-EQ",
    "NSE:SHRIRAMFIN-EQ", "NSE:LTIM-EQ",
]


class _AuthCallbackHandler(BaseHTTPRequestHandler):
    """Tiny HTTP handler to capture the OAuth redirect and extract auth_code."""
    auth_code = None
    got_callback = False

    def do_GET(self):
        parsed = urlparse(self.path)

        # Ignore favicon requests
        if parsed.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return

        query = parse_qs(parsed.query)
        code = query.get("auth_code", [None])[0]
        if code:
            _AuthCallbackHandler.auth_code = code

        _AuthCallbackHandler.got_callback = True

        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        status = "Authenticated!" if code else "No auth_code found"
        self.wfile.write(
            f"<html><body style='background:#111;color:#0f0;font-family:monospace;"
            f"display:flex;justify-content:center;align-items:center;height:100vh'>"
            f"<h1>BottomSin — {status} You can close this tab.</h1>"
            f"</body></html>".encode()
        )

    def log_message(self, format, *args):
        pass


class FyersFetcher:
    """
    Fetches market data from Fyers API v3.

    Drop-in replacement for NSEFetcher when Fyers credentials are configured.
    Falls back gracefully if not configured.
    """

    REDIRECT_URI = "http://127.0.0.1:8769"
    NIFTY50_CONSTITUENTS = FYERS_NIFTY50_CONSTITUENTS

    def __init__(self):
        self.client_id = os.getenv("FYERS_APP_ID", "")
        self.secret_key = os.getenv("FYERS_SECRET_ID", "")
        self.fyers: Optional[fyersModel.FyersModel] = None
        self._authenticated = False

        if self.is_configured():
            self._init_client()

    # ═══════════════════════════════════════════
    #  AUTH
    # ═══════════════════════════════════════════

    def is_configured(self) -> bool:
        return bool(self.client_id and self.secret_key)

    def _create_session(self):
        """Create a fresh SessionModel for auth."""
        return fyersModel.SessionModel(
            client_id=self.client_id,
            secret_key=self.secret_key,
            redirect_uri=self.REDIRECT_URI,
            response_type="code",
            state="bottomsin",
            grant_type="authorization_code",
        )

    def _init_client(self):
        """Try to load saved token, otherwise trigger browser auth."""
        token = self._load_saved_token()
        if token:
            self.fyers = fyersModel.FyersModel(
                client_id=self.client_id, is_async=False, token=token,
                log_path=str(BASE_DIR / "data" / "storage"),
            )
            try:
                profile = self.fyers.get_profile()
                if profile.get("s") == "ok":
                    logger.info(f"✅ Fyers authenticated as: {profile['data'].get('name', 'unknown')}")
                    self._authenticated = True
                    return
                else:
                    logger.warning("⚠️  Saved Fyers token expired, re-authenticating...")
            except Exception as e:
                logger.warning(f"⚠️  Token validation failed: {e}")

        # Need fresh auth
        token = self._browser_auth()
        if token:
            self.fyers = fyersModel.FyersModel(
                client_id=self.client_id, is_async=False, token=token,
                log_path=str(BASE_DIR / "data" / "storage"),
            )
            self._authenticated = True
            self._save_token(token)
            logger.info("✅ Fyers authenticated successfully (new token)")
        else:
            logger.error("❌ Fyers authentication failed — falling back to yfinance")

    def _browser_auth(self) -> Optional[str]:
        """Open browser for Fyers OAuth login, capture auth_code via local redirect."""
        session = self._create_session()
        auth_url = session.generate_authcode()

        print(f"\n  🔐 Opening Fyers login in browser...")
        print(f"  📎 URL: {auth_url}\n")

        # Start a temporary HTTP server to capture the redirect
        try:
            server = HTTPServer(("127.0.0.1", 8769), _AuthCallbackHandler)
            server.timeout = 5
        except OSError:
            logger.warning("Port 8769 busy — using manual auth")
            return self._manual_auth(auth_url)

        webbrowser.open(auth_url)

        # Wait for the callback (max 2 minutes)
        _AuthCallbackHandler.auth_code = None
        _AuthCallbackHandler.got_callback = False
        deadline = time.time() + 120

        while not _AuthCallbackHandler.got_callback and time.time() < deadline:
            server.handle_request()

        server.server_close()
        auth_code = _AuthCallbackHandler.auth_code

        if not auth_code:
            logger.warning("Auto-capture failed — trying manual mode")
            return self._manual_auth(auth_url)

        # Use a FRESH session for token exchange (critical — reusing session causes 'invalid grant type')
        return self._exchange_token(auth_code)

    def _manual_auth(self, auth_url: str) -> Optional[str]:
        """Fallback: ask user to paste the redirect URL."""
        print(f"\n  ⚠️  MANUAL AUTH MODE")
        print(f"  1. Open this URL: {auth_url}")
        print(f"  2. Login to Fyers")
        print(f"  3. Copy the FULL URL from the browser after redirect")
        print(f"  4. Paste it below:\n")

        try:
            redirect_url = input("  Paste redirect URL: ").strip()
        except (EOFError, KeyboardInterrupt):
            return None

        query = parse_qs(urlparse(redirect_url).query)
        auth_code = query.get("auth_code", [None])[0]

        if not auth_code:
            logger.error("No auth_code found in the pasted URL")
            return None

        return self._exchange_token(auth_code)

    def _exchange_token(self, auth_code: str) -> Optional[str]:
        """Exchange an auth_code for an access token using a fresh session."""
        logger.info(f"  🔑 Exchanging auth_code for token...")

        # IMPORTANT: create a fresh session — reusing the old one causes 'invalid grant type'
        fresh_session = self._create_session()
        fresh_session.set_token(auth_code)
        response = fresh_session.generate_token()

        if "access_token" in response:
            logger.info("  ✅ Got access token!")
            return response["access_token"]
        else:
            logger.error(f"  ❌ Token exchange failed: {response}")
            return None

    def _save_token(self, token: str):
        """Save token to disk with today's date."""
        data = {
            "token": token,
            "date": datetime.now().strftime("%Y-%m-%d"),
            "client_id": self.client_id,
        }
        TOKEN_FILE.write_text(json.dumps(data))

    def _load_saved_token(self) -> Optional[str]:
        """Load token if it was saved today (tokens expire daily)."""
        if not TOKEN_FILE.exists():
            return None
        try:
            data = json.loads(TOKEN_FILE.read_text())
            if data.get("date") == datetime.now().strftime("%Y-%m-%d") and \
               data.get("client_id") == self.client_id:
                return data["token"]
        except (json.JSONDecodeError, KeyError):
            pass
        return None

    # ═══════════════════════════════════════════
    #  DATA FETCHING
    # ═══════════════════════════════════════════

    def _period_to_dates(self, period: str) -> tuple[str, str]:
        """Convert yfinance-style period to (start_date, end_date) strings."""
        end = datetime.now()
        mapping = {
            "1d": 1, "5d": 5, "1mo": 30, "3mo": 90,
            "6mo": 180, "1y": 365, "2y": 730, "5y": 1825,
        }
        days = mapping.get(period, 365)
        start = end - timedelta(days=days)
        return start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")

    def _fetch_history(
        self,
        symbol: str,
        period: str = "1y",
        resolution: str = "D",
    ) -> pd.DataFrame:
        """
        Fetch historical OHLCV candle data.

        Args:
            symbol: Fyers symbol (e.g. NSE:NIFTY50-INDEX)
            period: yfinance-compatible period string
            resolution: "D" for daily, "1" for 1-min, "5" for 5-min, etc.

        Returns:
            DataFrame with Open, High, Low, Close, Volume columns
        """
        if not self._authenticated or not self.fyers:
            logger.warning(f"Fyers not authenticated, cannot fetch {symbol}")
            return pd.DataFrame()

        range_from, range_to = self._period_to_dates(period)

        data = {
            "symbol": symbol,
            "resolution": resolution,
            "date_format": "1",
            "range_from": range_from,
            "range_to": range_to,
            "cont_flag": "1",
        }

        try:
            response = self.fyers.history(data=data)

            if response.get("s") != "ok":
                logger.warning(f"Fyers history error for {symbol}: {response.get('message', response)}")
                return pd.DataFrame()

            candles = response["candles"]
            df = pd.DataFrame(
                candles,
                columns=["timestamp", "Open", "High", "Low", "Close", "Volume"],
            )
            df.index = pd.to_datetime(df["timestamp"], unit="s")
            df.index.name = "Date"
            df.drop(columns=["timestamp"], inplace=True)

            logger.info(f"Fyers: fetched {len(df)} candles for {symbol} ({period})")
            return df

        except Exception as e:
            logger.error(f"Fyers fetch error for {symbol}: {e}")
            return pd.DataFrame()

    # ─────────────────────────────────────────────
    # Public API — matches NSEFetcher interface
    # ─────────────────────────────────────────────

    def fetch_nifty50(self, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
        """Fetch Nifty 50 data."""
        res = "D" if interval == "1d" else interval.replace("m", "")
        return self._fetch_history(FYERS_NIFTY50, period, res)

    def fetch_india_vix(self, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
        """Fetch India VIX data."""
        res = "D" if interval == "1d" else interval.replace("m", "")
        return self._fetch_history(FYERS_INDIA_VIX, period, res)

    def fetch_bank_nifty(self, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
        """Fetch Bank Nifty data."""
        res = "D" if interval == "1d" else interval.replace("m", "")
        return self._fetch_history(FYERS_BANK_NIFTY, period, res)

    def fetch_constituent_data(
        self,
        tickers: Optional[list] = None,
        period: str = "1y",
        interval: str = "1d",
    ) -> dict[str, pd.DataFrame]:
        """
        Fetch data for Nifty 50 constituents.
        Returns dict of {ticker: DataFrame}.
        """
        if tickers is None:
            tickers = FYERS_NIFTY50_CONSTITUENTS

        res = "D" if interval == "1d" else interval.replace("m", "")
        results = {}

        for symbol in tickers:
            df = self._fetch_history(symbol, period, res)
            if not df.empty:
                results[symbol] = df

        logger.info(f"Fyers: fetched {len(results)}/{len(tickers)} constituents")
        return results

    def fetch_quotes(self, symbols: list[str]) -> dict:
        """Fetch real-time quotes for multiple symbols."""
        if not self._authenticated or not self.fyers:
            return {}

        data = {"symbols": ",".join(symbols)}
        try:
            response = self.fyers.quotes(data=data)
            if response.get("s") == "ok":
                return {q["n"]: q["v"] for q in response.get("d", [])}
        except Exception as e:
            logger.error(f"Fyers quotes error: {e}")
        return {}

    # ─────────────────────────────────────────────
    # Utility methods (same as NSEFetcher)
    # ─────────────────────────────────────────────

    def calculate_drawdown(self, df: pd.DataFrame, lookback_days: int = 252) -> float:
        if df.empty or len(df) < 2:
            return 0.0
        recent = df.tail(lookback_days)
        peak = recent["High"].max()
        current = df["Close"].iloc[-1]
        return (current - peak) / peak if peak != 0 else 0.0

    def calculate_consecutive_red_days(self, df: pd.DataFrame, window: int = 7) -> int:
        if df.empty or len(df) < window:
            return 0
        recent = df.tail(window)
        return int((recent["Close"] < recent["Open"]).sum())

    def calculate_breadth(self, constituent_data: dict, dma_period: int = 200) -> dict:
        above_200 = above_50 = total = 0
        for ticker, df in constituent_data.items():
            if len(df) < dma_period:
                continue
            total += 1
            close = df["Close"].iloc[-1]
            if close > df["Close"].rolling(200).mean().iloc[-1]:
                above_200 += 1
            if close > df["Close"].rolling(50).mean().iloc[-1]:
                above_50 += 1
        if total == 0:
            return {"pct_above_200dma": 0.5, "pct_above_50dma": 0.5}
        return {
            "pct_above_200dma": above_200 / total,
            "pct_above_50dma": above_50 / total,
            "total_stocks": total,
            "above_200dma": above_200,
            "above_50dma": above_50,
        }

    def calculate_advance_decline(self, constituent_data: dict) -> float:
        advancers = decliners = 0
        for ticker, df in constituent_data.items():
            if len(df) < 2:
                continue
            if df["Close"].iloc[-1] > df["Close"].iloc[-2]:
                advancers += 1
            else:
                decliners += 1
        if decliners == 0:
            return float(advancers) if advancers > 0 else 1.0
        return advancers / decliners


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    from dotenv import load_dotenv
    load_dotenv()

    fetcher = FyersFetcher()
    if not fetcher.is_configured():
        print("❌ Fyers not configured. Add FYERS_APP_ID and FYERS_SECRET_ID to .env")
        sys.exit(1)

    print("\n📊 Fetching Nifty 50 via Fyers...")
    nifty = fetcher.fetch_nifty50(period="6mo")
    if not nifty.empty:
        print(f"  Latest close: {nifty['Close'].iloc[-1]:.2f}")
        print(f"  Drawdown: {fetcher.calculate_drawdown(nifty)*100:.1f}%")
        print(f"  Data range: {nifty.index[0].date()} → {nifty.index[-1].date()}")
        print(f"\n  Last 5 candles:")
        print(nifty.tail())

    print("\n📈 Fetching India VIX...")
    vix = fetcher.fetch_india_vix(period="3mo")
    if not vix.empty:
        print(f"  Current VIX: {vix['Close'].iloc[-1]:.2f}")

    print("\n🏗️ Fetching 5 constituents...")
    constituents = fetcher.fetch_constituent_data(
        tickers=FYERS_NIFTY50_CONSTITUENTS[:5], period="1y",
    )
    print(f"  Got data for: {list(constituents.keys())}")
