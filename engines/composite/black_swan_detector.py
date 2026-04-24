"""
BottomSin — Black Swan Detector
Detects sudden, catastrophic market events that require immediate action.
This runs as a FAST PATH — bypasses the normal pipeline for instant alerts.
"""

import pandas as pd
import numpy as np
import feedparser
import requests
from datetime import datetime
from typing import Optional
import logging

from config.settings import (
    BLACK_SWAN_DETECTION as BSD,
    BLACK_SWAN_KEYWORDS,
    GLOBAL_INDICES,
    INR_USD_SYMBOL,
    NEWS_RSS_FEEDS,
    GLOBAL_THRESHOLDS,
)
from data.ingestion.global_fetcher import GlobalFetcher

logger = logging.getLogger(__name__)


class BlackSwanDetector:
    """
    Detects sudden, catastrophic market events requiring immediate alert.

    This is a FAST-PATH module — it runs independently of the normal pipeline
    and triggers emergency alerts immediately when detected.

    Types of Black Swan Events:
    1. Flash Crash: Sudden intraday drop >5% (circuit breaker territory)
    2. VIX Explosion: VIX spikes >40% in a day or crosses 35
    3. Gap Down: Market opens 3%+ below previous close
    4. Volume Anomaly: 5x+ normal volume (panic selling)
    5. Currency Shock: INR depreciates 2%+ in a day
    6. Global Contagion: Major global index crashes 4%+
    7. News Shock: High-severity catastrophic keywords in headlines

    Severity Levels:
    - MODERATE (60-79): Unusual activity — heightened monitoring
    - HIGH (80-89): Significant event — consider hedging
    - CRITICAL (90-100): Catastrophic — take immediate action
    """

    def __init__(self):
        self._last_alert_time = None
        self._cooldown_minutes = 30  # Don't spam alerts
        self.global_fetcher = GlobalFetcher()

    def evaluate(
        self,
        nifty_df: pd.DataFrame,
        vix_df: pd.DataFrame,
        global_data: Optional[dict] = None,
    ) -> dict:
        """
        Fast evaluation of black swan conditions.
        Designed to run quickly — no heavy computations.

        Returns:
            dict with is_black_swan, severity, events, recommended_action
        """
        events = []
        total_severity = 0

        # ── 1. Flash Crash / Surge ──
        event = self._check_flash_crash(nifty_df)
        if event:
            events.append(event)
            total_severity += event["severity"]

        # ── 2. VIX Explosion ──
        event = self._check_vix_explosion(vix_df)
        if event:
            events.append(event)
            total_severity += event["severity"]

        # ── 3. Gap Down / Gap Up ──
        event = self._check_gap(nifty_df)
        if event:
            events.append(event)
            total_severity += event["severity"]

        # ── 4. Volume Anomaly ──
        event = self._check_volume_anomaly(nifty_df)
        if event:
            events.append(event)
            total_severity += event["severity"]

        # ── 5. Currency Shock ──
        event = self._check_currency_shock()
        if event:
            events.append(event)
            total_severity += event["severity"]

        # ── 6. Global Contagion ──
        event = self._check_global_crash()
        if event:
            events.append(event)
            total_severity += event["severity"]

        # ── 7. US Futures Crash ──
        event = self.global_fetcher.check_us_futures_crash(
            threshold=GLOBAL_THRESHOLDS["us_futures_crash_pct"]
        )
        if event:
            events.append(event)
            total_severity += event["severity"]

        # ── 8. DXY Spike ──
        event = self.global_fetcher.check_dxy_spike(
            threshold=GLOBAL_THRESHOLDS["dxy_spike_pct"]
        )
        if event:
            events.append(event)
            total_severity += event["severity"]

        # ── 9. Bond Yield Shock ──
        event = self.global_fetcher.check_bond_yield_shock(
            threshold=GLOBAL_THRESHOLDS["us_10y_spike_pct"]
        )
        if event:
            events.append(event)
            total_severity += event["severity"]

        # ── 10. Oil Shock (Commodity) ──
        event = self.global_fetcher.check_crude_oil_shock()
        if event:
            events.append(event)
            total_severity += event["severity"]

        # ── 11. Gold Flight to Safety (Commodity) ──
        event = self.global_fetcher.check_gold_flight_to_safety()
        if event:
            events.append(event)
            total_severity += event["severity"]

        # ── 12. Copper Slowdown (Commodity) ──
        event = self.global_fetcher.check_copper_slowdown()
        if event:
            events.append(event)
            total_severity += event["severity"]

        # ── 13. Energy Shock (multi-commodity) ──
        event = self.global_fetcher.check_energy_shock()
        if event:
            events.append(event)
            total_severity += event["severity"]

        # ── 14. Second-Order Commodity Shock ──
        event = self.global_fetcher.check_second_order_effects()
        if event:
            events.append(event)
            total_severity += event["severity"]

        # ── 14. News Shock ──
        event = self._check_news_shock()
        if event:
            events.append(event)
            total_severity += event["severity"]

        # Aggregate
        is_black_swan = len(events) > 0
        avg_severity = total_severity / len(events) if events else 0

        # Determine overall severity level
        if avg_severity >= BSD["severity_critical"]:
            severity_level = "CRITICAL"
        elif avg_severity >= BSD["severity_high"]:
            severity_level = "HIGH"
        elif avg_severity >= BSD["severity_moderate"]:
            severity_level = "MODERATE"
        else:
            severity_level = "LOW"

        # Compound severity: multiple events = worse
        if len(events) >= 3:
            severity_level = "CRITICAL"
        elif len(events) >= 2 and severity_level != "CRITICAL":
            severity_level = "HIGH"

        # Action recommendation
        action = self._recommend_action(events, severity_level)

        return {
            "is_black_swan": is_black_swan,
            "event_count": len(events),
            "events": events,
            "total_severity": round(total_severity, 1),
            "avg_severity": round(avg_severity, 1),
            "severity_level": severity_level,
            "recommended_action": action,
            "timestamp": datetime.now().isoformat(),
        }

    # ═══════════════════════════════════════════
    #  EVENT CHECKS
    # ═══════════════════════════════════════════

    def _check_flash_crash(self, df: pd.DataFrame) -> Optional[dict]:
        """Check for flash crash or flash surge."""
        if df.empty or len(df) < 2:
            return None

        last = df.iloc[-1]
        prev_close = df["Close"].iloc[-2]

        # Intraday move
        intraday_move = (last["Close"] - last["Open"]) / last["Open"]
        day_move = (last["Close"] - prev_close) / prev_close

        if day_move < BSD["circuit_breaker_pct"]:
            return {
                "type": "FLASH_CRASH",
                "emoji": "💥",
                "severity": 95,
                "detail": f"Market crashed {day_move*100:.1f}% — circuit breaker territory",
                "value": day_move,
            }

        if day_move > BSD["upper_circuit_pct"]:
            return {
                "type": "FLASH_SURGE",
                "emoji": "🚀",
                "severity": 70,
                "detail": f"Market surged +{day_move*100:.1f}% — unusual upside",
                "value": day_move,
            }

        return None

    def _check_vix_explosion(self, vix_df: pd.DataFrame) -> Optional[dict]:
        """Check for sudden VIX spike."""
        if vix_df.empty or len(vix_df) < 2:
            return None

        current = vix_df["Close"].iloc[-1]
        previous = vix_df["Close"].iloc[-2]

        if previous <= 0:
            return None

        spike_pct = (current - previous) / previous

        if current > BSD["vix_black_swan"]:
            return {
                "type": "VIX_EXPLOSION",
                "emoji": "🌋",
                "severity": 90,
                "detail": f"India VIX at {current:.1f} (>{BSD['vix_black_swan']}), up {spike_pct*100:.0f}% today",
                "value": current,
            }

        if spike_pct > BSD["vix_spike_pct"]:
            return {
                "type": "VIX_SPIKE",
                "emoji": "⚡",
                "severity": 75,
                "detail": f"VIX spiked {spike_pct*100:.0f}% in one day ({previous:.1f} → {current:.1f})",
                "value": spike_pct,
            }

        return None

    def _check_gap(self, df: pd.DataFrame) -> Optional[dict]:
        """Check for gap down/up opening."""
        if df.empty or len(df) < 2:
            return None

        today_open = df["Open"].iloc[-1]
        prev_close = df["Close"].iloc[-2]

        if prev_close <= 0:
            return None

        gap_pct = (today_open - prev_close) / prev_close

        if gap_pct < BSD["gap_down_pct"]:
            return {
                "type": "GAP_DOWN",
                "emoji": "📉",
                "severity": 80,
                "detail": f"Market opened {gap_pct*100:.1f}% below previous close (Gap Down)",
                "value": gap_pct,
            }

        if gap_pct > BSD["gap_up_pct"]:
            return {
                "type": "GAP_UP",
                "emoji": "📈",
                "severity": 60,
                "detail": f"Market opened +{gap_pct*100:.1f}% above previous close (Gap Up)",
                "value": gap_pct,
            }

        return None

    def _check_volume_anomaly(self, df: pd.DataFrame) -> Optional[dict]:
        """Check for abnormal volume spike."""
        if len(df) < 21:
            return None

        avg_vol = df["Volume"].tail(20).iloc[:-1].mean()  # Exclude today
        today_vol = df["Volume"].iloc[-1]

        if avg_vol <= 0:
            return None

        vol_ratio = today_vol / avg_vol

        if vol_ratio > BSD["volume_black_swan_mult"]:
            return {
                "type": "VOLUME_ANOMALY",
                "emoji": "📊",
                "severity": 70,
                "detail": f"Volume {vol_ratio:.1f}x normal (>{BSD['volume_black_swan_mult']}x threshold)",
                "value": vol_ratio,
            }

        return None

    def _check_currency_shock(self) -> Optional[dict]:
        """Check for sudden INR depreciation."""
        try:
            import yfinance as yf
            inr = yf.Ticker(INR_USD_SYMBOL)
            hist = inr.history(period="5d")

            if len(hist) < 2:
                return None

            current = hist["Close"].iloc[-1]
            previous = hist["Close"].iloc[-2]
            change = (current - previous) / previous

            # INR depreciation = rate going up (more INR per USD)
            if change > BSD["inr_usd_spike_pct"]:
                return {
                    "type": "CURRENCY_SHOCK",
                    "emoji": "💱",
                    "severity": 80,
                    "detail": f"INR depreciated {change*100:.1f}% against USD ({previous:.2f} → {current:.2f})",
                    "value": change,
                }

        except Exception as e:
            logger.debug(f"Currency check failed: {e}")

        return None

    def _check_global_crash(self) -> Optional[dict]:
        """Check if any major global index has crashed significantly."""
        try:
            import yfinance as yf

            for name, symbol in [("S&P 500", "^GSPC"), ("Shanghai", "000001.SS")]:
                try:
                    ticker = yf.Ticker(symbol)
                    hist = ticker.history(period="5d")
                    if len(hist) < 2:
                        continue

                    change = (hist["Close"].iloc[-1] - hist["Close"].iloc[-2]) / hist["Close"].iloc[-2]
                    threshold = BSD["us_market_crash_pct"] if "S&P" in name else BSD["china_crash_pct"]

                    if change < threshold:
                        return {
                            "type": "GLOBAL_CONTAGION",
                            "emoji": "🌍",
                            "severity": 85,
                            "detail": f"{name} crashed {change*100:.1f}% — contagion risk for Indian markets",
                            "value": change,
                        }
                except Exception:
                    continue

        except Exception:
            pass

        return None

    def _check_news_shock(self) -> Optional[dict]:
        """Scan news headlines for catastrophic event keywords."""
        try:
            headlines = []
            for source, url in list(NEWS_RSS_FEEDS.items())[:2]:  # Limit for speed
                try:
                    feed = feedparser.parse(url)
                    for entry in feed.entries[:10]:
                        headlines.append(entry.get("title", ""))
                except Exception:
                    continue

            if not headlines:
                return None

            max_severity = 0
            worst_headline = ""
            matched_keywords = []

            for headline in headlines:
                h_lower = headline.lower()
                for keyword, weight in BLACK_SWAN_KEYWORDS.items():
                    if keyword in h_lower:
                        severity = weight * 20  # Scale 1-5 to 20-100
                        if severity > max_severity:
                            max_severity = severity
                            worst_headline = headline
                        matched_keywords.append(keyword)

            if max_severity >= 60:  # Only trigger on high-severity keywords
                return {
                    "type": "NEWS_SHOCK",
                    "emoji": "🗞️",
                    "severity": min(100, max_severity),
                    "detail": f"Catastrophic news: '{worst_headline[:80]}' | Keywords: {matched_keywords[:3]}",
                    "value": max_severity,
                }

        except Exception as e:
            logger.debug(f"News shock check failed: {e}")

        return None

    # ═══════════════════════════════════════════
    #  ACTION RECOMMENDATIONS
    # ═══════════════════════════════════════════

    def _recommend_action(self, events: list, severity: str) -> dict:
        """Generate action recommendations based on black swan severity."""
        if severity == "CRITICAL":
            return {
                "level": "🚨 EMERGENCY",
                "action": "HEDGE IMMEDIATELY or EXIT positions",
                "steps": [
                    "Sell/hedge 50-100% of equity exposure NOW",
                    "Buy Nifty PUT options for downside protection",
                    "Move to liquid funds / cash",
                    "Set strict stop-losses on all open positions",
                    "Monitor circuit breaker levels: Nifty -10%, -15%, -20%",
                ],
            }
        elif severity == "HIGH":
            return {
                "level": "⚠️ HIGH ALERT",
                "action": "Reduce exposure and prepare hedges",
                "steps": [
                    "Reduce equity exposure by 25-50%",
                    "Tighten stop-losses on all positions",
                    "Consider buying VIX calls or Nifty puts",
                    "Increase cash allocation",
                    "Avoid taking new long positions",
                ],
            }
        elif severity == "MODERATE":
            return {
                "level": "⚡ WATCH",
                "action": "Heightened monitoring, prepare contingency",
                "steps": [
                    "Monitor positions closely",
                    "Review stop-loss levels",
                    "Keep hedge instruments on watchlist",
                    "Avoid increasing position sizes",
                ],
            }
        else:
            return {
                "level": "✅ NORMAL",
                "action": "No immediate action needed",
                "steps": [],
            }

    def format_console_output(self, result: dict) -> str:
        """Format black swan detection results for console."""
        lines = []

        if not result["is_black_swan"]:
            return ""

        severity = result["severity_level"]
        emoji = {"CRITICAL": "🚨", "HIGH": "⚠️", "MODERATE": "⚡", "LOW": "ℹ️"}.get(severity, "")

        lines.append("")
        lines.append("╔" + "═" * 58 + "╗")
        lines.append("║" + f"  {emoji} BLACK SWAN DETECTED — {severity}".ljust(58) + "║")
        lines.append("║" + f"  {datetime.now().strftime('%d %b %Y, %H:%M IST')}".ljust(58) + "║")
        lines.append("╠" + "═" * 58 + "╣")

        for event in result["events"]:
            lines.append("║" + f"  {event['emoji']} {event['type']}".ljust(58) + "║")
            # Wrap detail text
            detail = event["detail"]
            while detail:
                chunk = detail[:52]
                detail = detail[52:]
                lines.append("║" + f"     {chunk}".ljust(58) + "║")
            lines.append("║" + f"     Severity: {event['severity']}/100".ljust(58) + "║")
            lines.append("║" + "".ljust(58) + "║")

        # Action
        action = result["recommended_action"]
        lines.append("╠" + "═" * 58 + "╣")
        lines.append("║" + f"  {action['level']}: {action['action'][:40]}".ljust(58) + "║")
        for step in action["steps"][:4]:
            lines.append("║" + f"    • {step[:52]}".ljust(58) + "║")

        lines.append("╚" + "═" * 58 + "╝")

        return "\n".join(lines)

    def format_telegram_alert(self, result: dict) -> str:
        """Format for emergency Telegram alert."""
        if not result["is_black_swan"]:
            return ""

        severity = result["severity_level"]

        msg = f"""🚨 *BottomSin — BLACK SWAN ALERT* 🚨
*Severity: {severity}*
*Time: {datetime.now().strftime('%d %b %Y, %H:%M IST')}*

"""
        for event in result["events"]:
            msg += f"{event['emoji']} *{event['type']}* (Severity: {event['severity']})\n"
            msg += f"   {event['detail']}\n\n"

        action = result["recommended_action"]
        msg += f"\n📋 *{action['level']}*: {action['action']}\n"
        for step in action["steps"]:
            msg += f"  • {step}\n"

        return msg
