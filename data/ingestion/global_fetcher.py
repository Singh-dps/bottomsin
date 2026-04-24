"""
BottomSin — Global Market Data Fetcher
Fetches and caches data for 13+ global indices and 7 commodities
to provide overnight signals, contagion scores, and commodity alerts.
"""

import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Optional
import logging
import time

from config.settings import GLOBAL_INDICES_FULL, GLOBAL_WEIGHTS, COMMODITIES, COMMODITY_THRESHOLDS

logger = logging.getLogger(__name__)


# Yahoo Finance → Fyers symbol mapping for global tickers
_YF_TO_FYERS = {
    # US Indices (not available on Fyers)
    "^GSPC": None,
    "^IXIC": None,                  # Nasdaq — not on Fyers
    "^DJI": None,                   # Dow — not on Fyers
    "^VIX": None,                   # CBOE VIX — not on Fyers
    # Asia
    "^N225": None,
    "000001.SS": None,
    "^HSI": None,
    "^KS11": None,
    "^STI": None,
    # Europe
    "^FTSE": None,
    "^GDAXI": None,
    # Macro
    "^TNX": None,
    "DX-Y.NYB": None,
    # Commodities (MCX or international)
    "CL=F": "MCX:CRUDEOIL26MAYFUT",
    "BZ=F": None,
    "NG=F": "MCX:NATURALGAS26MAYFUT",
    "GC=F": "MCX:GOLD26JUNFUT",
    "SI=F": "MCX:SILVER26MAYFUT",
    "HG=F": "MCX:COPPER26MAYFUT",
    "PL=F": None,
}


class GlobalFetcher:
    """
    Dedicated fetcher for global market data.
    Batch-fetches all indices in one call with a 5-minute cache.
    Supports Fyers API as data source (when available) with yfinance fallback.

    Key Outputs:
        get_global_snapshot()  → per-index returns + status
        get_overnight_signal() → pre-market signal based on US/Asia close
        get_contagion_score()  → 0-100 global risk-off momentum
    """

    def __init__(self, cache_ttl_seconds: int = 300, fyers_client=None):
        self.cache_ttl = cache_ttl_seconds
        self._cache = {}
        self._cache_time = None
        self._fyers = fyers_client  # Optional FyersFetcher instance

        # Build the ticker list from config (indices + commodities in one batch)
        self._index_meta = GLOBAL_INDICES_FULL
        self._commodity_meta = COMMODITIES
        self._index_symbols = [v["symbol"] for v in self._index_meta.values()]
        self._commodity_symbols = [v["symbol"] for v in self._commodity_meta.values()]
        self._symbols = self._index_symbols + self._commodity_symbols

    # ═══════════════════════════════════════════
    #  BATCH FETCH  (single yf.download call)
    # ═══════════════════════════════════════════

    def _fetch_batch(self, period: str = "1mo") -> dict[str, pd.DataFrame]:
        """
        Fetch all global indices and commodities.
        Uses Fyers for available symbols, yfinance for the rest.
        Returns dict of {yf_symbol: DataFrame}.
        """
        now = time.time()
        if self._cache and self._cache_time and (now - self._cache_time) < self.cache_ttl:
            logger.debug("Using cached global data")
            return self._cache

        result = {}

        # ── Try Fyers first for available symbols ──
        if self._fyers and self._fyers._authenticated:
            fyers_symbols = []
            fyers_to_yf = {}  # fyers_sym -> yf_sym mapping

            for yf_sym in self._symbols:
                fyers_sym = _YF_TO_FYERS.get(yf_sym)
                if fyers_sym:
                    fyers_symbols.append(fyers_sym)
                    fyers_to_yf[fyers_sym] = yf_sym

            if fyers_symbols:
                logger.info(f"🌍 Fetching {len(fyers_symbols)} tickers via Fyers...")
                for fyers_sym in fyers_symbols:
                    df = self._fyers._fetch_history(fyers_sym, period=period, resolution="D")
                    if not df.empty and len(df) >= 2:
                        yf_sym = fyers_to_yf[fyers_sym]
                        result[yf_sym] = df

        # ── yfinance for remaining symbols ──
        remaining = [s for s in self._symbols if s not in result]
        if remaining:
            logger.info(f"🌍 Fetching {len(remaining)} tickers via yfinance...")
            try:
                raw = yf.download(
                    remaining,
                    period=period,
                    interval="1d",
                    group_by="ticker",
                    threads=True,
                    progress=False,
                )

                if len(remaining) == 1:
                    sym = remaining[0]
                    if not raw.empty:
                        result[sym] = raw.copy()
                else:
                    for sym in remaining:
                        try:
                            df = raw[sym].dropna(how="all")
                            if not df.empty and len(df) >= 2:
                                result[sym] = df
                        except (KeyError, Exception):
                            continue
            except Exception as e:
                logger.warning(f"yfinance batch fetch failed: {e}")

        logger.info(f"  Fetched {len(result)}/{len(self._symbols)} tickers (indices + commodities)")
        self._cache = result
        self._cache_time = now
        return result

    # ═══════════════════════════════════════════
    #  GLOBAL SNAPSHOT
    # ═══════════════════════════════════════════

    def get_global_snapshot(self) -> dict:
        """
        Get a comprehensive snapshot of all global markets.

        Returns:
            {
                "indices": {
                    "sp500": {
                        "name": "S&P 500", "symbol": "^GSPC", "region": "US",
                        "price": 5200.0, "change_1d": -0.023, "change_5d": -0.05,
                        "change_1m": -0.08, "status": "red"
                    }, ...
                },
                "summary": {
                    "total": 13, "fetched": 11, "red_count": 7,
                    "green_count": 4, "pct_red": 0.636
                }
            }
        """
        batch = self._fetch_batch()
        indices = {}
        red_count = 0
        green_count = 0
        fetched = 0

        for key, meta in self._index_meta.items():
            symbol = meta["symbol"]
            df = batch.get(symbol)

            if df is None or df.empty or len(df) < 2:
                indices[key] = {
                    "name": meta["name"],
                    "symbol": symbol,
                    "region": meta["region"],
                    "price": 0,
                    "change_1d": 0,
                    "change_5d": 0,
                    "change_1m": 0,
                    "status": "unavailable",
                    "weight": meta.get("weight", 1.0),
                }
                continue

            fetched += 1
            close = df["Close"].dropna()
            if len(close) < 2:
                indices[key] = {
                    "name": meta["name"],
                    "symbol": symbol,
                    "region": meta["region"],
                    "price": 0,
                    "change_1d": 0,
                    "change_5d": 0,
                    "change_1m": 0,
                    "status": "unavailable",
                    "weight": meta.get("weight", 1.0),
                }
                continue

            price = float(close.iloc[-1])

            # Guard against NaN or 0 prices
            if np.isnan(price) or price == 0:
                indices[key] = {
                    "name": meta["name"],
                    "symbol": symbol,
                    "region": meta["region"],
                    "price": 0,
                    "change_1d": 0,
                    "change_5d": 0,
                    "change_1m": 0,
                    "status": "unavailable",
                    "weight": meta.get("weight", 1.0),
                }
                continue

            # 1-day return
            prev = float(close.iloc[-2])
            change_1d = float((price - prev) / prev) if prev != 0 else 0

            # 5-day return
            if len(close) >= 6:
                ref = float(close.iloc[-6])
                change_5d = float((price - ref) / ref) if ref != 0 else 0
            else:
                change_5d = change_1d

            # 1-month return (approx 21 trading days)
            if len(close) >= 22:
                ref = float(close.iloc[-22])
                change_1m = float((price - ref) / ref) if ref != 0 else 0
            else:
                change_1m = change_5d

            # Final NaN guard
            change_1d = 0 if np.isnan(change_1d) else change_1d
            change_5d = 0 if np.isnan(change_5d) else change_5d
            change_1m = 0 if np.isnan(change_1m) else change_1m

            status = "red" if change_1d < -0.001 else "green" if change_1d > 0.001 else "flat"
            if status == "red":
                red_count += 1
            elif status == "green":
                green_count += 1

            indices[key] = {
                "name": meta["name"],
                "symbol": symbol,
                "region": meta["region"],
                "price": round(price, 2),
                "change_1d": round(change_1d, 4),
                "change_5d": round(change_5d, 4),
                "change_1m": round(change_1m, 4),
                "status": status,
                "weight": meta.get("weight", 1.0),
            }

        total = len(self._index_meta)
        return {
            "indices": indices,
            "summary": {
                "total": total,
                "fetched": fetched,
                "red_count": red_count,
                "green_count": green_count,
                "pct_red": round(red_count / fetched, 3) if fetched > 0 else 0,
            },
            "timestamp": datetime.now().isoformat(),
        }

    # ═══════════════════════════════════════════
    #  OVERNIGHT SIGNAL
    # ═══════════════════════════════════════════

    def get_overnight_signal(self) -> dict:
        """
        Generate a pre-market signal based on how US closed
        and how Asia opened. Call this before Indian market opens.

        Returns:
            {
                "signal": "BEARISH" | "BULLISH" | "NEUTRAL",
                "strength": 0-100,
                "us_close": { avg return, individual },
                "asia_open": { avg return, individual },
                "detail": "..."
            }
        """
        snapshot = self.get_global_snapshot()
        indices = snapshot["indices"]

        # US markets (overnight for India)
        us_keys = ["sp500", "nasdaq", "dow"]
        us_returns = []
        for k in us_keys:
            if k in indices and indices[k]["status"] != "unavailable":
                val = indices[k]["change_1d"]
                if not np.isnan(val):
                    us_returns.append(val)

        us_avg = float(np.nanmean(us_returns)) if us_returns else 0.0

        # Asia markets (same-morning for India)
        asia_keys = ["nikkei", "shanghai", "hang_seng", "kospi", "sti"]
        asia_returns = []
        for k in asia_keys:
            if k in indices and indices[k]["status"] != "unavailable":
                val = indices[k]["change_1d"]
                if not np.isnan(val):
                    asia_returns.append(val)

        asia_avg = float(np.nanmean(asia_returns)) if asia_returns else 0.0

        # US VIX level
        vix_data = indices.get("us_vix", {})
        us_vix = vix_data.get("price", 0)
        us_vix_change = vix_data.get("change_1d", 0)

        # DXY (Dollar Index) — rising DXY = bad for EM
        dxy_data = indices.get("dxy", {})
        dxy_change = dxy_data.get("change_1d", 0)

        # US 10Y yield
        us10y_data = indices.get("us_10y", {})
        us10y_change = us10y_data.get("change_1d", 0)

        # Composite overnight signal
        # Weights: US close (50%) + Asia open (30%) + VIX direction (10%) + DXY (10%)
        composite = (
            us_avg * 0.50
            + asia_avg * 0.30
            + (-us_vix_change * 0.005) * 0.10  # VIX up = bad
            + (-dxy_change * 0.005) * 0.10      # DXY up = bad for EM
        )

        # Handle NaN composite
        if np.isnan(composite):
            composite = 0.0

        # Determine signal
        if composite < -0.01:
            signal = "BEARISH"
            strength = min(100, int(abs(composite) * 2000))
        elif composite > 0.01:
            signal = "BULLISH"
            strength = min(100, int(composite * 2000))
        else:
            signal = "NEUTRAL"
            strength = int(abs(composite) * 1000)

        detail_parts = []
        if us_returns:
            detail_parts.append(f"US: {us_avg*100:+.1f}%")
        if asia_returns:
            detail_parts.append(f"Asia: {asia_avg*100:+.1f}%")
        if us_vix > 0:
            detail_parts.append(f"VIX: {us_vix:.1f} ({us_vix_change*100:+.1f}%)")
        if dxy_change != 0:
            detail_parts.append(f"DXY: {dxy_change*100:+.2f}%")

        return {
            "signal": signal,
            "strength": strength,
            "composite": round(composite, 6),
            "us_close": {
                "avg_return": round(us_avg, 4),
                "indices": {k: indices.get(k, {}).get("change_1d", 0) for k in us_keys},
            },
            "asia_open": {
                "avg_return": round(asia_avg, 4),
                "indices": {k: indices.get(k, {}).get("change_1d", 0) for k in asia_keys},
            },
            "us_vix": round(us_vix, 2),
            "us_vix_change": round(us_vix_change, 4),
            "dxy_change": round(dxy_change, 4),
            "us_10y_change": round(us10y_change, 4),
            "detail": " | ".join(detail_parts),
        }

    # ═══════════════════════════════════════════
    #  CONTAGION SCORE
    # ═══════════════════════════════════════════

    def get_contagion_score(self) -> dict:
        """
        Calculate a weighted 0-100 global contagion (risk-off) score.
        Higher = more global risk-off momentum.

        Uses GLOBAL_WEIGHTS to give US markets more influence than smaller markets.
        """
        snapshot = self.get_global_snapshot()
        indices = snapshot["indices"]

        weighted_score = 0
        total_weight = 0

        details = []

        for key, data in indices.items():
            if data["status"] == "unavailable":
                continue

            weight = data.get("weight", 1.0)
            total_weight += weight
            change = data["change_1d"]

            # Convert negative return to risk contribution
            # -1% return with weight 3.0 → contributes more than -1% with weight 1.0
            if change < 0:
                # Scale: -1% → 20pts, -2% → 40pts, -5% → 100pts (capped)
                risk_contribution = min(100, abs(change) * 2000) * weight
                weighted_score += risk_contribution
                details.append(f"{data['name']}: {change*100:+.1f}% (w={weight})")

        if total_weight == 0:
            return {"score": 0, "level": "NONE", "details": []}

        # Normalize to 0-100
        max_possible = total_weight * 100  # If every index dropped 5%+
        score = min(100, (weighted_score / max_possible) * 100 * 3)  # Scale factor

        # Also factor in breadth: how many indices are red
        pct_red = snapshot["summary"]["pct_red"]
        breadth_penalty = pct_red * 20  # Up to 20 points from sheer breadth

        final_score = min(100, score + breadth_penalty)

        if final_score >= 70:
            level = "CRITICAL"
        elif final_score >= 50:
            level = "HIGH"
        elif final_score >= 30:
            level = "MODERATE"
        elif final_score >= 10:
            level = "LOW"
        else:
            level = "NONE"

        return {
            "score": round(final_score, 1),
            "level": level,
            "pct_red": round(pct_red, 3),
            "red_count": snapshot["summary"]["red_count"],
            "total_fetched": snapshot["summary"]["fetched"],
            "details": details[:5],
        }

    # ═══════════════════════════════════════════
    #  SPECIFIC CHECKS (for detectors)
    # ═══════════════════════════════════════════

    def check_us_futures_crash(self, threshold: float = -0.02) -> Optional[dict]:
        """Check if US markets closed sharply negative (proxy for futures)."""
        snapshot = self.get_global_snapshot()
        indices = snapshot["indices"]

        for key in ["sp500", "nasdaq", "dow"]:
            data = indices.get(key, {})
            if data.get("status") == "unavailable":
                continue
            if data.get("change_1d", 0) < threshold:
                return {
                    "type": "US_FUTURES_CRASH",
                    "emoji": "🇺🇸",
                    "severity": 80,
                    "detail": f"{data['name']} closed {data['change_1d']*100:.1f}% — expect India gap-down",
                    "value": data["change_1d"],
                }
        return None

    def check_dxy_spike(self, threshold: float = 0.01) -> Optional[dict]:
        """Check if Dollar Index is spiking (bad for EM)."""
        snapshot = self.get_global_snapshot()
        dxy = snapshot["indices"].get("dxy", {})
        if dxy.get("status") == "unavailable":
            return None

        change = dxy.get("change_1d", 0)
        if change > threshold:
            return {
                "type": "DXY_SPIKE",
                "emoji": "💵",
                "severity": 70,
                "detail": f"Dollar Index surged {change*100:+.2f}% — EM capital flight risk",
                "value": change,
            }
        return None

    def check_bond_yield_shock(self, threshold: float = 0.03) -> Optional[dict]:
        """Check if US 10Y yield is spiking sharply."""
        snapshot = self.get_global_snapshot()
        us10y = snapshot["indices"].get("us_10y", {})
        if us10y.get("status") == "unavailable":
            return None

        change = us10y.get("change_1d", 0)
        if change > threshold:
            return {
                "type": "BOND_YIELD_SHOCK",
                "emoji": "📈",
                "severity": 75,
                "detail": f"US 10Y yield spiked {change*100:+.1f}% — risk-off globally",
                "value": change,
            }
        return None

    def check_global_euphoria(self) -> bool:
        """Check if all global markets are green (risk-on overstretch)."""
        snapshot = self.get_global_snapshot()
        summary = snapshot["summary"]

        # Need at least 80% green + US VIX low
        pct_green = summary["green_count"] / summary["fetched"] if summary["fetched"] > 0 else 0
        us_vix = snapshot["indices"].get("us_vix", {}).get("price", 20)

        return pct_green >= 0.80 and us_vix < 15

    # ═══════════════════════════════════════════
    #  COMMODITY SNAPSHOT
    # ═══════════════════════════════════════════

    def get_commodity_snapshot(self) -> dict:
        """
        Get price and return data for all tracked commodities.

        Returns:
            {
                "commodities": {
                    "crude_oil": {
                        "name": "Crude Oil (WTI)", "symbol": "CL=F",
                        "category": "Energy", "price": 72.50,
                        "change_1d": 0.025, "change_5d": 0.04,
                        "status": "green", "india_impact": "negative"
                    }, ...
                },
                "summary": { ... }
            }
        """
        batch = self._fetch_batch()
        commodities = {}
        energy_up = 0
        energy_down = 0
        metals_up = 0
        metals_down = 0

        for key, meta in self._commodity_meta.items():
            symbol = meta["symbol"]
            df = batch.get(symbol)

            if df is None or df.empty or len(df) < 2:
                commodities[key] = {
                    "name": meta["name"],
                    "symbol": symbol,
                    "category": meta["category"],
                    "price": 0,
                    "change_1d": 0,
                    "change_5d": 0,
                    "change_1m": 0,
                    "status": "unavailable",
                    "weight": meta.get("weight", 1.0),
                    "india_impact": meta.get("india_impact", "neutral"),
                }
                continue

            close = df["Close"].dropna()
            if len(close) < 2:
                commodities[key] = {
                    "name": meta["name"], "symbol": symbol,
                    "category": meta["category"], "price": 0,
                    "change_1d": 0, "change_5d": 0, "change_1m": 0,
                    "status": "unavailable",
                    "weight": meta.get("weight", 1.0),
                    "india_impact": meta.get("india_impact", "neutral"),
                }
                continue

            price = float(close.iloc[-1])
            if np.isnan(price) or price == 0:
                commodities[key] = {
                    "name": meta["name"], "symbol": symbol,
                    "category": meta["category"], "price": 0,
                    "change_1d": 0, "change_5d": 0, "change_1m": 0,
                    "status": "unavailable",
                    "weight": meta.get("weight", 1.0),
                    "india_impact": meta.get("india_impact", "neutral"),
                }
                continue

            prev = float(close.iloc[-2])
            change_1d = float((price - prev) / prev) if prev != 0 else 0

            if len(close) >= 6:
                ref = float(close.iloc[-6])
                change_5d = float((price - ref) / ref) if ref != 0 else 0
            else:
                change_5d = change_1d

            if len(close) >= 22:
                ref = float(close.iloc[-22])
                change_1m = float((price - ref) / ref) if ref != 0 else 0
            else:
                change_1m = change_5d

            change_1d = 0 if np.isnan(change_1d) else change_1d
            change_5d = 0 if np.isnan(change_5d) else change_5d
            change_1m = 0 if np.isnan(change_1m) else change_1m

            status = "red" if change_1d < -0.001 else "green" if change_1d > 0.001 else "flat"

            # Track sector moves
            if meta["category"] == "Energy":
                if change_1d > 0.01:
                    energy_up += 1
                elif change_1d < -0.01:
                    energy_down += 1
            else:
                if change_1d > 0.01:
                    metals_up += 1
                elif change_1d < -0.01:
                    metals_down += 1

            commodities[key] = {
                "name": meta["name"],
                "symbol": symbol,
                "category": meta["category"],
                "price": round(price, 2),
                "change_1d": round(change_1d, 4),
                "change_5d": round(change_5d, 4),
                "change_1m": round(change_1m, 4),
                "status": status,
                "weight": meta.get("weight", 1.0),
                "india_impact": meta.get("india_impact", "neutral"),
            }

        # Compute India impact summary
        crude = commodities.get("crude_oil", {})
        gold = commodities.get("gold", {})
        copper = commodities.get("copper", {})

        india_signal = "NEUTRAL"
        if crude.get("change_1d", 0) > 0.03:
            india_signal = "BEARISH"  # Oil spiking = bad for India
        elif crude.get("change_1d", 0) < -0.03 and copper.get("change_1d", 0) > 0:
            india_signal = "BULLISH"   # Oil dropping + copper up = goldilocks for India
        elif gold.get("change_1d", 0) > 0.02 and crude.get("change_1d", 0) > 0:
            india_signal = "BEARISH"   # Gold + oil both up = inflation + risk-off

        return {
            "commodities": commodities,
            "summary": {
                "total": len(self._commodity_meta),
                "energy_up": energy_up,
                "energy_down": energy_down,
                "metals_up": metals_up,
                "metals_down": metals_down,
                "india_signal": india_signal,
            },
            "timestamp": datetime.now().isoformat(),
        }

    # ═══════════════════════════════════════════
    #  COMMODITY ALERTS (for detectors)
    # ═══════════════════════════════════════════

    def check_crude_oil_shock(self) -> Optional[dict]:
        """Check if crude oil spiked sharply — bearish for India (net importer)."""
        snap = self.get_commodity_snapshot()
        crude = snap["commodities"].get("crude_oil", {})
        brent = snap["commodities"].get("brent", {})

        if crude.get("status") == "unavailable":
            return None

        change = crude.get("change_1d", 0)
        brent_change = brent.get("change_1d", 0)

        if change > COMMODITY_THRESHOLDS["crude_spike_pct"]:
            return {
                "type": "OIL_SHOCK",
                "emoji": "🛢️",
                "severity": 75,
                "detail": (
                    f"Crude oil spiked {change*100:+.1f}% "
                    f"(Brent: {brent_change*100:+.1f}%) — bearish for India"
                ),
                "value": change,
            }
        return None

    def check_gold_flight_to_safety(self) -> Optional[dict]:
        """Check if gold is surging — risk-off signal."""
        snap = self.get_commodity_snapshot()
        gold = snap["commodities"].get("gold", {})

        if gold.get("status") == "unavailable":
            return None

        change = gold.get("change_1d", 0)
        if change > COMMODITY_THRESHOLDS["gold_surge_pct"]:
            return {
                "type": "GOLD_FLIGHT_TO_SAFETY",
                "emoji": "🥇",
                "severity": 65,
                "detail": (
                    f"Gold surged {change*100:+.1f}% — flight to safety, "
                    f"risk-off signal for equities"
                ),
                "value": change,
            }
        return None

    def check_copper_slowdown(self) -> Optional[dict]:
        """Check if copper is crashing — global slowdown signal."""
        snap = self.get_commodity_snapshot()
        copper = snap["commodities"].get("copper", {})

        if copper.get("status") == "unavailable":
            return None

        change = copper.get("change_1d", 0)
        if change < COMMODITY_THRESHOLDS["copper_crash_pct"]:
            return {
                "type": "COPPER_SLOWDOWN",
                "emoji": "🔩",
                "severity": 70,
                "detail": (
                    f"Copper crashed {change*100:.1f}% — "
                    f"Dr. Copper signals global economic slowdown"
                ),
                "value": change,
            }
        return None

    def check_energy_shock(self) -> Optional[dict]:
        """Check if multiple energy commodities are spiking (oil shock)."""
        snap = self.get_commodity_snapshot()
        energy_spikes = []

        for key in ["crude_oil", "brent", "natural_gas"]:
            c = snap["commodities"].get(key, {})
            if c.get("status") == "unavailable":
                continue
            if c.get("change_1d", 0) > 0.03:  # 3%+ spike
                energy_spikes.append(f"{c['name']}: {c['change_1d']*100:+.1f}%")

        if len(energy_spikes) >= COMMODITY_THRESHOLDS["energy_spike_count"]:
            return {
                "type": "ENERGY_SHOCK",
                "emoji": "⛽",
                "severity": 80,
                "detail": (
                    f"{len(energy_spikes)} energy commodities spiking — "
                    f"{', '.join(energy_spikes)}"
                ),
                "value": len(energy_spikes),
            }
        return None

    def check_second_order_effects(self) -> Optional[dict]:
        """
        Check for 2nd order cross-commodity effects.
        e.g., War in oil producing nation: Crude surges, Gold flat/down (money shifts to oil),
        Silver/Copper crash (industrial demand evaporates).
        """
        snap = self.get_commodity_snapshot()
        commodities = snap.get("commodities", {})

        crude = commodities.get("crude_oil", {})
        gold = commodities.get("gold", {})
        silver = commodities.get("silver", {})
        copper = commodities.get("copper", {})

        crude_c = crude.get("change_1d", 0) if crude.get("status") != "unavailable" else 0
        gold_c = gold.get("change_1d", 0) if gold.get("status") != "unavailable" else 0
        silver_c = silver.get("change_1d", 0) if silver.get("status") != "unavailable" else 0
        copper_c = copper.get("change_1d", 0) if copper.get("status") != "unavailable" else 0

        # Scenario 1: Stagflationary Oil Shock (War in Oil Nation)
        # Crude is spiking aggressively, Gold is relatively weak compared to oil, 
        # and Industrial metals (Silver/Copper) are crashing.
        if crude_c > 0.03 and gold_c < 0.01 and (silver_c < -0.02 or copper_c < -0.02):
            return {
                "type": "2ND_ORDER_WAR_OIL_SHOCK",
                "emoji": "☢️",
                "severity": 85,
                "detail": (
                    f"2nd Order Shock: Crude surging ({crude_c*100:+.1f}%), "
                    f"but industrial metals crash (Silver/Copper). "
                    "Suggests industrial demand destruction."
                ),
                "value": crude_c,
            }

        # Scenario 2: Broad Flight to Safety (General War/Panic)
        # Both Gold and Silver spiking, Crude isn't the main driver
        if gold_c > 0.02 and silver_c > 0.02 and crude_c < 0.02:
            return {
                "type": "2ND_ORDER_FLIGHT_TO_SAFETY",
                "emoji": "🛡️",
                "severity": 70,
                "detail": (
                    f"2nd Order Shock: Broad flight to safety. Gold and Silver surging "
                    f"({gold_c*100:+.1f}% / {silver_c*100:+.1f}%) without massive oil pressure. "
                    "Major risk-off global sentiment."
                ),
                "value": gold_c,
            }

        return None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    fetcher = GlobalFetcher()

    print("\n🌍 Global Snapshot:")
    snap = fetcher.get_global_snapshot()
    for key, data in snap["indices"].items():
        status_emoji = "🔴" if data["status"] == "red" else "🟢" if data["status"] == "green" else "⚪"
        print(f"  {status_emoji} {data['name']:20s}  {data['price']:>10,.1f}  1D: {data['change_1d']*100:+.1f}%  5D: {data['change_5d']*100:+.1f}%")
    print(f"  Summary: {snap['summary']}")

    print("\n🌙 Overnight Signal:")
    sig = fetcher.get_overnight_signal()
    print(f"  Signal: {sig['signal']} (strength: {sig['strength']})")
    print(f"  Detail: {sig['detail']}")

    print("\n🦠 Contagion Score:")
    cont = fetcher.get_contagion_score()
    print(f"  Score: {cont['score']}/100 ({cont['level']})")

    print("\n🛢️ Commodity Snapshot:")
    csnap = fetcher.get_commodity_snapshot()
    for key, data in csnap["commodities"].items():
        status_emoji = "🔴" if data["status"] == "red" else "🟢" if data["status"] == "green" else "⚪"
        impact = {"negative": "⚠️", "positive": "✅", "mixed": "🔄"}.get(data["india_impact"], "")
        print(f"  {status_emoji} {data['name']:20s}  {data['price']:>10,.2f}  1D: {data['change_1d']*100:+.1f}%  India: {impact}")
    print(f"  India signal: {csnap['summary']['india_signal']}")
