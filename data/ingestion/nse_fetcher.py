"""
BottomSin — NSE Market Data Fetcher
Fetches Nifty 50, India VIX, and constituent data using yfinance + jugaad-data.
"""

import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Optional
import logging

from config.settings import (
    NIFTY50_SYMBOL, INDIA_VIX_SYMBOL, BANK_NIFTY_SYMBOL
)

logger = logging.getLogger(__name__)


class NSEFetcher:
    """Fetches market data from NSE via yfinance and jugaad-data."""

    # Nifty 50 constituent tickers (NSE format for yfinance)
    NIFTY50_CONSTITUENTS = [
        "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "ICICIBANK.NS",
        "HINDUNILVR.NS", "ITC.NS", "SBIN.NS", "BHARTIARTL.NS", "KOTAKBANK.NS",
        "LT.NS", "AXISBANK.NS", "BAJFINANCE.NS", "ASIANPAINT.NS", "MARUTI.NS",
        "HCLTECH.NS", "WIPRO.NS", "SUNPHARMA.NS", "TITAN.NS", "ULTRACEMCO.NS",
        "NESTLEIND.NS", "TATAMOTORS.NS", "TATASTEEL.NS", "POWERGRID.NS", "NTPC.NS",
        "TECHM.NS", "ONGC.NS", "JSWSTEEL.NS", "BAJAJFINSV.NS", "INDUSINDBK.NS",
        "HINDALCO.NS", "M&M.NS", "DIVISLAB.NS", "ADANIENT.NS", "ADANIPORTS.NS",
        "DRREDDY.NS", "CIPLA.NS", "GRASIM.NS", "APOLLOHOSP.NS", "EICHERMOT.NS",
        "TATACONSUM.NS", "SBILIFE.NS", "HDFCLIFE.NS", "BPCL.NS", "BRITANNIA.NS",
        "COALINDIA.NS", "BAJAJ-AUTO.NS", "HEROMOTOCO.NS", "SHRIRAMFIN.NS", "LTIM.NS",
    ]

    def fetch_index_data(
        self,
        symbol: str = NIFTY50_SYMBOL,
        period: str = "1y",
        interval: str = "1d",
    ) -> pd.DataFrame:
        """
        Fetch OHLCV data for an index.

        Args:
            symbol: Yahoo Finance symbol (^NSEI for Nifty 50)
            period: Data period (1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, 10y, max)
            interval: Data interval (1m, 2m, 5m, 15m, 30m, 60m, 90m, 1h, 1d, 5d, 1wk, 1mo)

        Returns:
            DataFrame with OHLCV data
        """
        try:
            ticker = yf.Ticker(symbol)
            df = ticker.history(period=period, interval=interval)

            if df.empty:
                logger.warning(f"No data returned for {symbol}")
                return pd.DataFrame()

            df.index = df.index.tz_localize(None)  # Remove timezone
            logger.info(f"Fetched {len(df)} rows for {symbol} ({period}, {interval})")
            return df

        except Exception as e:
            logger.error(f"Error fetching {symbol}: {e}")
            return pd.DataFrame()

    def fetch_nifty50(self, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
        """Fetch Nifty 50 data."""
        return self.fetch_index_data(NIFTY50_SYMBOL, period, interval)

    def fetch_india_vix(self, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
        """Fetch India VIX data."""
        return self.fetch_index_data(INDIA_VIX_SYMBOL, period, interval)

    def fetch_bank_nifty(self, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
        """Fetch Bank Nifty data."""
        return self.fetch_index_data(BANK_NIFTY_SYMBOL, period, interval)

    def fetch_constituent_data(
        self,
        tickers: Optional[list] = None,
        period: str = "1y",
        interval: str = "1d",
    ) -> dict[str, pd.DataFrame]:
        """
        Fetch data for all Nifty 50 constituents.
        Returns dict of {ticker: DataFrame}.
        """
        if tickers is None:
            tickers = self.NIFTY50_CONSTITUENTS

        results = {}
        for ticker_symbol in tickers:
            try:
                ticker = yf.Ticker(ticker_symbol)
                df = ticker.history(period=period, interval=interval)
                if not df.empty:
                    df.index = df.index.tz_localize(None)
                    results[ticker_symbol] = df
            except Exception as e:
                logger.warning(f"Failed to fetch {ticker_symbol}: {e}")
                continue

        logger.info(f"Fetched data for {len(results)}/{len(tickers)} constituents")
        return results

    def calculate_drawdown(self, df: pd.DataFrame, lookback_days: int = 252) -> float:
        """
        Calculate current drawdown from the high within the lookback period.

        Returns:
            Drawdown as negative float (e.g., -0.15 for -15%)
        """
        if df.empty or len(df) < 2:
            return 0.0

        recent = df.tail(lookback_days)
        peak = recent["High"].max()
        current = df["Close"].iloc[-1]

        if peak == 0:
            return 0.0

        return (current - peak) / peak

    def calculate_consecutive_red_days(self, df: pd.DataFrame, window: int = 7) -> int:
        """
        Count number of red (close < open) days in the last `window` trading sessions.
        """
        if df.empty or len(df) < window:
            return 0

        recent = df.tail(window)
        red_days = (recent["Close"] < recent["Open"]).sum()
        return int(red_days)

    def calculate_breadth(
        self,
        constituent_data: dict[str, pd.DataFrame],
        dma_period: int = 200,
    ) -> dict:
        """
        Calculate market breadth indicators.

        Returns:
            dict with pct_above_200dma, pct_above_50dma
        """
        above_200 = 0
        above_50 = 0
        total = 0

        for ticker, df in constituent_data.items():
            if len(df) < dma_period:
                continue

            total += 1
            close = df["Close"].iloc[-1]

            dma_200 = df["Close"].rolling(200).mean().iloc[-1]
            dma_50 = df["Close"].rolling(50).mean().iloc[-1]

            if close > dma_200:
                above_200 += 1
            if close > dma_50:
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

    def calculate_advance_decline(
        self, constituent_data: dict[str, pd.DataFrame]
    ) -> float:
        """
        Calculate advance/decline ratio for the last trading day.
        Returns ratio > 1 = more advancers, < 1 = more decliners.
        """
        advancers = 0
        decliners = 0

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
    fetcher = NSEFetcher()

    print("📊 Fetching Nifty 50 data...")
    nifty = fetcher.fetch_nifty50(period="6mo")
    if not nifty.empty:
        print(f"  Latest close: {nifty['Close'].iloc[-1]:.2f}")
        print(f"  Drawdown: {fetcher.calculate_drawdown(nifty)*100:.1f}%")
        print(f"  Red days (last 7): {fetcher.calculate_consecutive_red_days(nifty)}")

    print("\n📈 Fetching India VIX...")
    vix = fetcher.fetch_india_vix(period="3mo")
    if not vix.empty:
        print(f"  Current VIX: {vix['Close'].iloc[-1]:.2f}")

    print("\n🏗️ Fetching constituent data (first 10)...")
    constituents = fetcher.fetch_constituent_data(
        tickers=fetcher.NIFTY50_CONSTITUENTS[:10], period="1y"
    )
    breadth = fetcher.calculate_breadth(constituents)
    print(f"  Breadth: {breadth}")
    print(f"  A/D Ratio: {fetcher.calculate_advance_decline(constituents):.2f}")
