"""
BottomSin — Sentiment & News Score Aggregator
Analyzes news headlines, social media, and Google Trends for peak fear detection.
Uses contrarian logic: maximum fear = bottom is near.
"""

import feedparser
import requests
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Optional
import logging
import re

try:
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
    VADER_AVAILABLE = True
except ImportError:
    VADER_AVAILABLE = False

try:
    from pytrends.request import TrendReq
    PYTRENDS_AVAILABLE = True
except ImportError:
    PYTRENDS_AVAILABLE = False

from config.settings import (
    SENTIMENT_WEIGHTS,
    NEWS_RSS_FEEDS,
    GOOGLE_TRENDS_KEYWORDS,
)

logger = logging.getLogger(__name__)


class SentimentScorer:
    """
    Generates a Sentiment Score (0-100) using contrarian logic.
    Higher fear/panic = higher bottom probability score.

    Sources:
    - Financial news headlines (RSS feeds)
    - Google Trends for crash-related searches
    - Social media sentiment (Reddit)
    - YouTube panic content detection
    """

    # Crash/fear keywords with severity weights
    FEAR_KEYWORDS = {
        # High severity (weight 3)
        "crash": 3, "collapse": 3, "bloodbath": 3, "carnage": 3,
        "meltdown": 3, "recession": 3, "panic": 3, "plunge": 3,
        "capitulation": 3, "sell everything": 3, "worst since": 3,

        # Medium severity (weight 2)
        "tumble": 2, "free fall": 2, "bear market": 2, "crisis": 2,
        "fear": 2, "rout": 2, "slump": 2, "tank": 2,
        "wipeout": 2, "exodus": 2, "flee": 2, "dump": 2,

        # Low severity (weight 1)
        "decline": 1, "drop": 1, "fall": 1, "correction": 1,
        "sell-off": 1, "selloff": 1, "weak": 1, "negative": 1,
        "volatile": 1, "uncertainty": 1, "caution": 1, "risk": 1,
    }

    # Recovery/bottom keywords (positive contrarian signals)
    BOTTOM_KEYWORDS = {
        "bottom": 2, "opportunity": 2, "value buying": 3, "oversold": 3,
        "dii buying": 2, "support": 1, "accumulate": 2, "long term": 1,
        "buy the dip": 2, "wall of worry": 3, "capitulation over": 3,
    }

    def __init__(self):
        self.weights = SENTIMENT_WEIGHTS
        if VADER_AVAILABLE:
            self.vader = SentimentIntensityAnalyzer()
        else:
            self.vader = None
            logger.warning("VADER sentiment not available — install vaderSentiment")

    def calculate_score(self) -> dict:
        """
        Calculate composite sentiment score.
        Higher score = more fear = higher bottom probability (contrarian).
        """
        scores = {}
        details = {}

        # ── 1. News Headline Sentiment (25%) ──
        scores["news_sentiment"], details["news_sentiment"] = self._score_news()

        # ── 2. Social Media Fear Gauge (25%) ──
        scores["social_media_fear"], details["social_media_fear"] = self._score_social()

        # ── 3. Google Trends (15%) ──
        scores["google_trends"], details["google_trends"] = self._score_google_trends()

        # ── 4. YouTube Panic Content (10%) ──
        scores["youtube_panic"], details["youtube_panic"] = self._score_youtube()

        # ── 5. FII Selling Pace (15%) ──
        scores["fii_selling_pace"], details["fii_selling_pace"] = 0, "Handled by Fundamental Engine"

        # ── 6. MF Redemptions (10%) ──
        scores["mf_redemptions"], details["mf_redemptions"] = 0, "AMFI data not yet implemented"

        # ── Weighted Total ──
        total = sum(
            scores[key] * self.weights[key]
            for key in scores
            if key in self.weights
        )
        total = min(100, max(0, total))

        return {
            "total_score": round(total, 1),
            "individual_scores": {k: round(v, 1) for k, v in scores.items()},
            "details": details,
            "timestamp": datetime.now().isoformat(),
        }

    # ═══════════════════════════════════════════
    #  NEWS ANALYSIS
    # ═══════════════════════════════════════════

    def _score_news(self) -> tuple:
        """
        Analyze financial news headlines for fear/panic.
        Uses RSS feeds from MoneyControl, ET, LiveMint, BS.
        """
        headlines = self._fetch_headlines()

        if not headlines:
            return 0, "Could not fetch news headlines"

        fear_score = 0
        bottom_score = 0
        fear_headlines = []
        bottom_headlines = []

        for headline in headlines:
            headline_lower = headline.lower()

            # Check fear keywords
            for keyword, weight in self.FEAR_KEYWORDS.items():
                if keyword in headline_lower:
                    fear_score += weight
                    if headline not in fear_headlines:
                        fear_headlines.append(headline)

            # Check bottom keywords (contrarian positive)
            for keyword, weight in self.BOTTOM_KEYWORDS.items():
                if keyword in headline_lower:
                    bottom_score += weight
                    if headline not in bottom_headlines:
                        bottom_headlines.append(headline)

            # VADER sentiment (more nuanced)
            if self.vader:
                sentiment = self.vader.polarity_scores(headline)
                if sentiment["compound"] < -0.5:
                    fear_score += 2
                elif sentiment["compound"] < -0.2:
                    fear_score += 1

        # Normalize: more fear = higher score (contrarian)
        max_possible = len(headlines) * 3  # If every headline is maximum fear
        if max_possible > 0:
            normalized_fear = min(100, (fear_score / max_possible) * 200)
        else:
            normalized_fear = 0

        # Bonus for bottom keywords appearing DURING fear
        if fear_score > 10 and bottom_score > 5:
            normalized_fear = min(100, normalized_fear + 15)

        detail = (
            f"Headlines analyzed: {len(headlines)}, "
            f"Fear score: {fear_score}, "
            f"Bottom keywords: {bottom_score}, "
            f"Top fear: {fear_headlines[:3] if fear_headlines else 'None'}"
        )

        return normalized_fear, detail

    def _fetch_headlines(self, max_per_source: int = 15) -> list:
        """Fetch headlines from all configured RSS feeds."""
        headlines = []

        for source, url in NEWS_RSS_FEEDS.items():
            try:
                feed = feedparser.parse(url)
                for entry in feed.entries[:max_per_source]:
                    title = entry.get("title", "").strip()
                    if title:
                        headlines.append(title)
                logger.debug(f"Fetched {len(feed.entries)} from {source}")
            except Exception as e:
                logger.warning(f"Failed to fetch {source} RSS: {e}")

        logger.info(f"Total headlines fetched: {len(headlines)}")
        return headlines

    # ═══════════════════════════════════════════
    #  SOCIAL MEDIA ANALYSIS
    # ═══════════════════════════════════════════

    def _score_social(self) -> tuple:
        """
        Analyze social media for fear/panic.
        Currently uses keyword analysis on Reddit-like content.
        """
        # For now, use a simplified approach with news data
        # Full implementation would use Reddit API (praw) + Twitter API
        try:
            # Try to get subreddit sentiment
            social_data = self._fetch_reddit_sentiment()
            if social_data:
                return social_data["score"], social_data["detail"]
        except Exception as e:
            logger.debug(f"Reddit sentiment fetch failed: {e}")

        return 0, "Social media analysis requires API setup (Reddit/Twitter)"

    def _fetch_reddit_sentiment(self) -> Optional[dict]:
        """
        Fetch and analyze sentiment from Indian finance subreddits.
        Requires REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET in .env
        """
        try:
            import praw
            from config.settings import REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET

            if not REDDIT_CLIENT_ID or not REDDIT_CLIENT_SECRET:
                return None

            reddit = praw.Reddit(
                client_id=REDDIT_CLIENT_ID,
                client_secret=REDDIT_CLIENT_SECRET,
                user_agent="BottomSin/1.0",
            )

            fear_count = 0
            total_posts = 0

            for subreddit_name in ["IndianStreetBets", "IndiaInvestments"]:
                subreddit = reddit.subreddit(subreddit_name)
                for post in subreddit.hot(limit=25):
                    total_posts += 1
                    title_lower = post.title.lower()
                    for keyword in self.FEAR_KEYWORDS:
                        if keyword in title_lower:
                            fear_count += self.FEAR_KEYWORDS[keyword]

            if total_posts > 0:
                score = min(100, (fear_count / total_posts) * 50)
            else:
                score = 0

            return {
                "score": score,
                "detail": f"Reddit: {total_posts} posts, fear signals: {fear_count}",
            }

        except ImportError:
            return None
        except Exception as e:
            logger.debug(f"Reddit fetch error: {e}")
            return None

    # ═══════════════════════════════════════════
    #  GOOGLE TRENDS
    # ═══════════════════════════════════════════

    def _score_google_trends(self) -> tuple:
        """
        Check Google Trends for crash-related searches in India.
        High search interest in "market crash" = retail panic = contrarian buy.
        """
        if not PYTRENDS_AVAILABLE:
            return 0, "pytrends not installed"

        try:
            pytrends = TrendReq(hl="en-IN", tz=330)  # IST offset

            # Use 2 main keywords to avoid rate limiting
            keywords = GOOGLE_TRENDS_KEYWORDS[:2]
            pytrends.build_payload(keywords, cat=0, timeframe="today 3-m", geo="IN")

            df = pytrends.interest_over_time()

            if df.empty:
                return 0, "No Google Trends data"

            # Get the latest interest values
            latest_values = {}
            for kw in keywords:
                if kw in df.columns:
                    latest_values[kw] = int(df[kw].iloc[-1])

            # Average interest across keywords
            avg_interest = np.mean(list(latest_values.values())) if latest_values else 0

            # Score: high interest = high fear = higher bottom signal
            if avg_interest > 80:
                score = 100
            elif avg_interest > 60:
                score = 75
            elif avg_interest > 40:
                score = 45
            elif avg_interest > 20:
                score = 20
            else:
                score = 0

            detail = f"Google Trends interest: {avg_interest:.0f}/100, Keywords: {latest_values}"
            return score, detail

        except Exception as e:
            logger.warning(f"Google Trends fetch failed: {e}")
            return 0, f"Google Trends error: {str(e)[:100]}"

    # ═══════════════════════════════════════════
    #  YOUTUBE PANIC DETECTION
    # ═══════════════════════════════════════════

    def _score_youtube(self) -> tuple:
        """
        Detect panic content on YouTube finance channels.
        Searches for crash-related titles in trending finance videos.
        """
        # Simplified: search YouTube RSS/web for crash content
        try:
            search_url = "https://www.youtube.com/results?search_query=india+stock+market+crash+2026"
            headers = {"User-Agent": "Mozilla/5.0"}
            response = requests.get(search_url, headers=headers, timeout=10)

            if response.status_code != 200:
                return 0, "YouTube fetch failed"

            # Count crash-related keywords in the response
            content = response.text.lower()
            crash_mentions = sum(
                content.count(kw.lower())
                for kw in ["crash", "bloodbath", "meltdown", "panic", "sell"]
            )

            # Very rough scoring
            if crash_mentions > 50:
                score = 80
            elif crash_mentions > 30:
                score = 60
            elif crash_mentions > 15:
                score = 35
            else:
                score = 10

            detail = f"YouTube crash keyword density: {crash_mentions} mentions"
            return score, detail

        except Exception as e:
            logger.debug(f"YouTube analysis failed: {e}")
            return 0, f"YouTube analysis unavailable: {str(e)[:50]}"


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    scorer = SentimentScorer()

    print("📰 Calculating sentiment score...")
    result = scorer.calculate_score()

    print(f"\n{'='*50}")
    print(f"  📰 SENTIMENT SCORE: {result['total_score']}/100")
    print(f"{'='*50}")
    for indicator, score in result["individual_scores"].items():
        weight = SENTIMENT_WEIGHTS.get(indicator, 0) * 100
        print(f"    {indicator:22s}: {score:5.1f}/100  (weight: {weight:.0f}%)")
        if indicator in result["details"]:
            detail = result["details"][indicator]
            # Truncate long details
            if len(str(detail)) > 120:
                detail = str(detail)[:120] + "..."
            print(f"      └─ {detail}")
