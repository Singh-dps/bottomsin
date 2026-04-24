"""
BottomSin — Technical Indicators
Calculates all technical indicators using pure pandas/numpy (no pandas-ta dependency).
"""

import pandas as pd
import numpy as np
from typing import Optional
import logging

from config.settings import TECHNICAL_PARAMS as TP

logger = logging.getLogger(__name__)


class TechnicalIndicators:
    """
    Computes technical indicators on OHLCV data.
    Pure pandas/numpy implementation — no external TA library needed.
    """

    def compute_all(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Compute all technical indicators on the given OHLCV DataFrame.
        Adds columns for each indicator.
        """
        if df.empty or len(df) < 50:
            logger.warning("Insufficient data for technical analysis")
            return df

        df = df.copy()

        # ── Momentum ──
        df = self.add_rsi(df)
        df = self.add_stochastic(df)
        df = self.add_williams_r(df)

        # ── Trend ──
        df = self.add_macd(df)
        df = self.add_ema(df, period=200)
        df = self.add_ema(df, period=50)
        df = self.add_ema(df, period=20)
        df = self.add_supertrend(df)
        df = self.add_adx(df)

        # ── Volatility ──
        df = self.add_bollinger_bands(df)
        df = self.add_atr(df)

        # ── Volume ──
        df = self.add_obv(df)
        df = self.add_volume_sma(df)
        df["volume_ratio"] = df["Volume"] / df["volume_sma_20"]

        return df

    # ═══════════════════════════════════════════
    #  MOMENTUM INDICATORS
    # ═══════════════════════════════════════════

    def add_rsi(self, df: pd.DataFrame, period: int = None) -> pd.DataFrame:
        """RSI using Wilder's smoothing method."""
        period = period or TP["rsi_period"]
        delta = df["Close"].diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)

        avg_gain = gain.ewm(alpha=1 / period, min_periods=period).mean()
        avg_loss = loss.ewm(alpha=1 / period, min_periods=period).mean()

        rs = avg_gain / avg_loss
        df[f"rsi_{period}"] = 100 - (100 / (1 + rs))
        return df

    def add_stochastic(self, df: pd.DataFrame, k: int = 14, d: int = 3) -> pd.DataFrame:
        """Stochastic Oscillator (%K, %D)."""
        low_min = df["Low"].rolling(window=k).min()
        high_max = df["High"].rolling(window=k).max()

        df["stoch_k"] = 100 * (df["Close"] - low_min) / (high_max - low_min)
        df["stoch_d"] = df["stoch_k"].rolling(window=d).mean()
        return df

    def add_williams_r(self, df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
        """Williams %R."""
        high_max = df["High"].rolling(window=period).max()
        low_min = df["Low"].rolling(window=period).min()

        df["williams_r"] = -100 * (high_max - df["Close"]) / (high_max - low_min)
        return df

    # ═══════════════════════════════════════════
    #  TREND INDICATORS
    # ═══════════════════════════════════════════

    def add_macd(self, df: pd.DataFrame) -> pd.DataFrame:
        """MACD (line, signal, histogram)."""
        fast = TP["macd_fast"]
        slow = TP["macd_slow"]
        signal = TP["macd_signal"]

        ema_fast = df["Close"].ewm(span=fast, adjust=False).mean()
        ema_slow = df["Close"].ewm(span=slow, adjust=False).mean()

        df["macd_line"] = ema_fast - ema_slow
        df["macd_signal"] = df["macd_line"].ewm(span=signal, adjust=False).mean()
        df["macd_histogram"] = df["macd_line"] - df["macd_signal"]
        return df

    def add_ema(self, df: pd.DataFrame, period: int = 200) -> pd.DataFrame:
        """Exponential Moving Average."""
        df[f"ema_{period}"] = df["Close"].ewm(span=period, adjust=False).mean()
        return df

    def add_supertrend(self, df: pd.DataFrame) -> pd.DataFrame:
        """Supertrend indicator."""
        period = TP["supertrend_period"]
        multiplier = TP["supertrend_multiplier"]

        # ATR
        tr = pd.DataFrame()
        tr["h-l"] = df["High"] - df["Low"]
        tr["h-pc"] = (df["High"] - df["Close"].shift(1)).abs()
        tr["l-pc"] = (df["Low"] - df["Close"].shift(1)).abs()
        tr["tr"] = tr[["h-l", "h-pc", "l-pc"]].max(axis=1)
        atr = tr["tr"].rolling(window=period).mean()

        hl2 = (df["High"] + df["Low"]) / 2
        upper_band = hl2 + multiplier * atr
        lower_band = hl2 - multiplier * atr

        supertrend = pd.Series(index=df.index, dtype=float)
        direction = pd.Series(index=df.index, dtype=float)

        supertrend.iloc[0] = upper_band.iloc[0]
        direction.iloc[0] = -1

        for i in range(1, len(df)):
            if df["Close"].iloc[i] > upper_band.iloc[i - 1]:
                direction.iloc[i] = 1
            elif df["Close"].iloc[i] < lower_band.iloc[i - 1]:
                direction.iloc[i] = -1
            else:
                direction.iloc[i] = direction.iloc[i - 1]

            if direction.iloc[i] == 1:
                supertrend.iloc[i] = lower_band.iloc[i]
                if not np.isnan(supertrend.iloc[i - 1]) and direction.iloc[i - 1] == 1:
                    supertrend.iloc[i] = max(supertrend.iloc[i], supertrend.iloc[i - 1])
            else:
                supertrend.iloc[i] = upper_band.iloc[i]
                if not np.isnan(supertrend.iloc[i - 1]) and direction.iloc[i - 1] == -1:
                    supertrend.iloc[i] = min(supertrend.iloc[i], supertrend.iloc[i - 1])

        df["supertrend"] = supertrend
        df["supertrend_dir"] = direction
        return df

    def add_adx(self, df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
        """Average Directional Index (ADX)."""
        high = df["High"]
        low = df["Low"]
        close = df["Close"]

        plus_dm = high.diff()
        minus_dm = -low.diff()

        plus_dm[plus_dm < 0] = 0
        minus_dm[minus_dm < 0] = 0

        # Where +DM < -DM, +DM = 0 and vice versa
        mask = plus_dm < minus_dm
        plus_dm[mask] = 0
        minus_dm[~mask] = 0

        tr = pd.DataFrame()
        tr["h-l"] = high - low
        tr["h-pc"] = (high - close.shift(1)).abs()
        tr["l-pc"] = (low - close.shift(1)).abs()
        true_range = tr.max(axis=1)

        atr = true_range.ewm(alpha=1 / period, min_periods=period).mean()
        plus_di = 100 * (plus_dm.ewm(alpha=1 / period, min_periods=period).mean() / atr)
        minus_di = 100 * (minus_dm.ewm(alpha=1 / period, min_periods=period).mean() / atr)

        dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di)
        df["adx"] = dx.ewm(alpha=1 / period, min_periods=period).mean()
        df["di_plus"] = plus_di
        df["di_minus"] = minus_di
        return df

    # ═══════════════════════════════════════════
    #  VOLATILITY INDICATORS
    # ═══════════════════════════════════════════

    def add_bollinger_bands(self, df: pd.DataFrame) -> pd.DataFrame:
        """Bollinger Bands (upper, middle, lower)."""
        period = TP["bb_period"]
        std_mult = TP["bb_std"]

        df["bb_mid"] = df["Close"].rolling(window=period).mean()
        bb_std = df["Close"].rolling(window=period).std()
        df["bb_upper"] = df["bb_mid"] + std_mult * bb_std
        df["bb_lower"] = df["bb_mid"] - std_mult * bb_std
        df["bb_bandwidth"] = (df["bb_upper"] - df["bb_lower"]) / df["bb_mid"]

        return df

    def add_atr(self, df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
        """Average True Range."""
        tr = pd.DataFrame()
        tr["h-l"] = df["High"] - df["Low"]
        tr["h-pc"] = (df["High"] - df["Close"].shift(1)).abs()
        tr["l-pc"] = (df["Low"] - df["Close"].shift(1)).abs()
        true_range = tr.max(axis=1)

        df[f"atr_{period}"] = true_range.rolling(window=period).mean()
        return df

    # ═══════════════════════════════════════════
    #  VOLUME INDICATORS
    # ═══════════════════════════════════════════

    def add_obv(self, df: pd.DataFrame) -> pd.DataFrame:
        """On-Balance Volume."""
        direction = np.sign(df["Close"].diff())
        df["obv"] = (direction * df["Volume"]).cumsum()
        return df

    def add_volume_sma(self, df: pd.DataFrame, period: int = 20) -> pd.DataFrame:
        """Volume SMA."""
        df[f"volume_sma_{period}"] = df["Volume"].rolling(window=period).mean()
        return df

    # ═══════════════════════════════════════════
    #  PATTERN DETECTION
    # ═══════════════════════════════════════════

    def detect_bullish_divergence(self, df: pd.DataFrame, lookback: int = 20) -> dict:
        """
        Detect bullish divergence: price makes lower low but RSI makes higher low.
        """
        if len(df) < lookback or "rsi_14" not in df.columns:
            return {"detected": False, "strength": 0, "details": "Insufficient data"}

        recent = df.tail(lookback)
        price = recent["Close"]
        rsi = recent["rsi_14"].dropna()

        if len(rsi) < lookback:
            return {"detected": False, "strength": 0, "details": "Insufficient RSI data"}

        mid = len(recent) // 2
        first_half_price_min = price.iloc[:mid].min()
        second_half_price_min = price.iloc[mid:].min()
        first_half_rsi_min = rsi.iloc[:mid].min()
        second_half_rsi_min = rsi.iloc[mid:].min()

        if second_half_price_min < first_half_price_min and second_half_rsi_min > first_half_rsi_min:
            price_diff = (first_half_price_min - second_half_price_min) / first_half_price_min
            rsi_diff = second_half_rsi_min - first_half_rsi_min
            strength = min(100, (price_diff * 1000 + rsi_diff * 2))

            return {
                "detected": True,
                "strength": strength,
                "details": f"Price LL: {second_half_price_min:.0f} vs {first_half_price_min:.0f}, "
                          f"RSI HL: {second_half_rsi_min:.1f} vs {first_half_rsi_min:.1f}",
            }

        return {"detected": False, "strength": 0, "details": "No divergence found"}

    def detect_volume_climax(self, df: pd.DataFrame) -> dict:
        """Detect volume climax (capitulation selling)."""
        if len(df) < 21 or "volume_sma_20" not in df.columns:
            return {"detected": False, "strength": 0, "details": "Insufficient data"}

        climax_found = False
        max_vol_ratio = 0

        for i in range(-5, 0):
            if abs(i) > len(df):
                continue
            row = df.iloc[i]
            vsma = row.get("volume_sma_20", 0)
            if vsma <= 0:
                continue
            vr = row["Volume"] / vsma
            is_red_candle = row["Close"] < row["Open"]

            if vr > TP["volume_climax_multiplier"] and is_red_candle:
                climax_found = True
                max_vol_ratio = max(max_vol_ratio, vr)

        if climax_found:
            strength = min(100, (max_vol_ratio / TP["volume_climax_multiplier"]) * 60)
            return {
                "detected": True,
                "strength": strength,
                "details": f"Volume climax: {max_vol_ratio:.1f}x avg on red candle",
            }

        return {"detected": False, "strength": 0, "details": "No volume climax"}

    def detect_capitulation_candle(self, df: pd.DataFrame) -> dict:
        """Detect capitulation candle: large red body, long lower wick, high volume."""
        if len(df) < 2:
            return {"detected": False, "strength": 0, "details": "Insufficient data"}

        last = df.iloc[-1]
        body = abs(last["Close"] - last["Open"])
        lower_wick = min(last["Open"], last["Close"]) - last["Low"]
        total_range = last["High"] - last["Low"]

        if total_range == 0:
            return {"detected": False, "strength": 0, "details": "No range"}

        is_red = last["Close"] < last["Open"]
        has_long_lower_wick = lower_wick >= body

        vol_ratio = 1.0
        if "volume_sma_20" in df.columns:
            vsma = last.get("volume_sma_20", 0)
            if vsma > 0:
                vol_ratio = last["Volume"] / vsma

        if is_red and has_long_lower_wick and vol_ratio > 2.0:
            strength = min(100, vol_ratio * 20 + (lower_wick / body if body > 0 else 0) * 20)
            return {
                "detected": True,
                "strength": strength,
                "details": f"Capitulation: body={body:.0f}, wick={lower_wick:.0f}, vol={vol_ratio:.1f}x",
            }

        return {"detected": False, "strength": 0, "details": "No capitulation"}

    def detect_supertrend_flip(self, df: pd.DataFrame) -> dict:
        """Detect Supertrend direction change from bearish to bullish."""
        if "supertrend_dir" not in df.columns or len(df) < 3:
            return {"detected": False, "strength": 0, "details": "No supertrend data"}

        current_dir = df["supertrend_dir"].iloc[-1]
        prev_dir = df["supertrend_dir"].iloc[-2]

        if prev_dir == -1 and current_dir == 1:
            return {
                "detected": True,
                "strength": 70,
                "details": "Supertrend flipped BEARISH → BULLISH",
            }

        dir_label = "BULLISH" if current_dir == 1 else "BEARISH"
        return {"detected": False, "strength": 0, "details": f"Supertrend: {dir_label}"}

    def get_vix_analysis(self, vix_df: pd.DataFrame) -> dict:
        """Analyze India VIX for bottom signals."""
        if vix_df.empty or len(vix_df) < 10:
            return {"score": 0, "current": 0, "peak": 0, "declining": False}

        current_vix = vix_df["Close"].iloc[-1]
        vix_20_avg = vix_df["Close"].tail(20).mean()
        recent_peak = vix_df["Close"].tail(10).max()

        last_3 = vix_df["Close"].tail(3)
        declining = all(last_3.iloc[i] < last_3.iloc[i - 1] for i in range(1, len(last_3)))

        score = 0
        if current_vix > 25:
            score += 30
        if recent_peak > 30 and declining:
            score += 50
        if current_vix > vix_20_avg * 1.5:
            score += 20

        return {
            "score": min(100, score),
            "current": current_vix,
            "peak": recent_peak,
            "avg_20": vix_20_avg,
            "declining": declining,
        }
