"""
BottomSin — Telegram Alert Bot
Sends formatted bottom signals via Telegram.
"""

import logging
from datetime import datetime
from typing import Optional

try:
    from telegram import Bot
    from telegram.constants import ParseMode
    TELEGRAM_AVAILABLE = True
except ImportError:
    TELEGRAM_AVAILABLE = False

from config.settings import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID

logger = logging.getLogger(__name__)


class TelegramAlert:
    """Sends BottomSin alerts via Telegram bot."""

    def __init__(self, token: str = None, chat_id: str = None):
        self.token = token or TELEGRAM_BOT_TOKEN
        self.chat_id = chat_id or TELEGRAM_CHAT_ID
        self.bot = None

        if TELEGRAM_AVAILABLE and self.token:
            self.bot = Bot(token=self.token)

    def format_alert(self, result: dict) -> str:
        """Format bottom signal result into a Telegram message."""

        score = result["final_score"]
        tech = result["technical_score"]
        fund = result["fundamental_score"]
        sent = result["sentiment_score"]
        signal = result["signal_name"]
        action = result["signal_action"]

        tech_bar = "█" * int(tech / 10) + "░" * (10 - int(tech / 10))
        fund_bar = "█" * int(fund / 10) + "░" * (10 - int(fund / 10))
        sent_bar = "█" * int(sent / 10) + "░" * (10 - int(sent / 10))

        crash = result.get("crash_context", {})
        crash_status = f"ACTIVE (Day {crash.get('crash_day_count', '?')})" if crash.get("crash_active") else "Monitoring"

        msg = f"""🔻 *BottomSin Alert* — {datetime.now().strftime('%d %b %Y, %H:%M')}

📊 *CRASH STATUS:* {crash_status}

━━━ *BOTTOM SCORE: {score:.0f}/100* {signal} ━━━

🔧 Technical:    `{tech:5.1f}/100  {tech_bar}`
📊 Fundamental:  `{fund:5.1f}/100  {fund_bar}`
📰 Sentiment:    `{sent:5.1f}/100  {sent_bar}`
"""

        # Confidence
        mult = result.get("confidence_multiplier", 1.0)
        if mult != 1.0:
            msg += f"\n🎯 Confidence: ×{mult:.2f}\n"

        # Key signals
        signals = result.get("key_signals", [])
        if signals:
            msg += "\n🔑 *KEY SIGNALS:*\n"
            for sig in signals[:6]:
                msg += f"{sig['status']} {sig['indicator'].replace('_', ' ').title()}: {sig['score']:.0f}/100\n"

        # Action
        alloc = result.get("suggested_allocation", {})
        msg += f"\n📋 *ACTION:* {action}\n"
        if alloc.get("total_pct", 0) > 0:
            msg += f"💰 *Deploy: {alloc['total_pct']}% of crash capital*\n"
            for inst in alloc.get("instruments", [])[:4]:
                msg += f"  • {inst}\n"

        return msg

    async def send_alert(self, result: dict) -> bool:
        """Send alert via Telegram bot."""
        if not self.bot or not self.chat_id:
            logger.warning("Telegram bot not configured. Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env")
            return False/mo

        try:
            message = self.format_alert(result)
            await self.bot.send_message(
                chat_id=self.chat_id,
                text=message,
                parse_mode=ParseMode.MARKDOWN,
            )
            logger.info(f"✅ Telegram alert sent (score: {result['final_score']})")
            return True
        except Exception as e:
            logger.error(f"Failed to send Telegram alert: {e}")
            return False

    def send_alert_sync(self, result: dict) -> bool:
        """Synchronous wrapper for sending alerts."""
        import asyncio
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # We're inside an async context — schedule it
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as pool:
                    future = pool.submit(asyncio.run, self.send_alert(result))
                    return future.result(timeout=30)
            else:
                return loop.run_until_complete(self.send_alert(result))
        except RuntimeError:
            return asyncio.run(self.send_alert(result))

    def is_configured(self) -> bool:
        """Check if Telegram is properly configured."""
        return bool(self.bot and self.chat_id)


if __name__ == "__main__":
    # Test with sample data
    alert = TelegramAlert()

    sample_result = {
        "final_score": 72.5,
        "technical_score": 78.0,
        "fundamental_score": 65.0,
        "sentiment_score": 58.0,
        "confidence_multiplier": 1.15,
        "signal_name": "🔴 SCALE IN",
        "signal_action": "Strong bottom — deploy 50% capital",
        "crash_context": {"crash_active": True, "crash_day_count": 12},
        "key_signals": [
            {"status": "✅", "indicator": "rsi", "score": 85, "detail": "RSI=24"},
            {"status": "✅", "indicator": "india_vix", "score": 75, "detail": "VIX declining"},
            {"status": "✅", "indicator": "volume_climax", "score": 70, "detail": "Climax detected"},
        ],
        "suggested_allocation": {
            "total_pct": 50,
            "instruments": [
                "Nifty 50 ETF (15%)",
                "Bank Nifty ETF (10%)",
                "HDFC Bank, Reliance, TCS, Infy (15%)",
                "Select mid-caps (10%)",
            ],
        },
    }

    print(alert.format_alert(sample_result))

    if alert.is_configured():
        print("\n✅ Telegram is configured. Sending test alert...")
        alert.send_alert_sync(sample_result)
    else:
        print("\n⚠️ Telegram not configured. Add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID to .env")
