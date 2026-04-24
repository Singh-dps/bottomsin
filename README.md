# BottomSin — Indian Market Regime Detection Engine

BottomSin is a comprehensive market regime detection system for the Indian stock market. It detects market tops, breakdowns, black swan events, and potential market bottoms using Technical, Fundamental, and Sentiment analysis engines.

## Prerequisites
- Python 3.9+
- Virtual environment (recommended)
- Background running capability for scheduled tasks

## Setup Instructions

1. **Activate the Virtual Environment:**
   If you have a `.venv` directory, activate it:
   - On macOS/Linux:
     ```bash
     source .venv/bin/activate
     ```

2. **Install Dependencies:**
   Install required Python packages:
   ```bash
   pip install -r requirements.txt
   ```
   *(Note: Ensure you have `fastapi` and `uvicorn` installed if you plan to run the API, as `api.py` relies on them.)*

3. **Configure Environment Variables:**
   Copy the example environment file:
   ```bash
   cp .env.example .env
   ```
   Edit `.env` to add your Telegram bot credentials (for alerts) and Reddit API keys (for sentiment analysis).

4. **Initialize the Database:**
   Before running the application, initialize the local database:
   ```bash
   python main.py --init-db
   ```

## Running the Application

There are multiple ways to run BottomSin depending on your needs.

### 1. Market Regime Scheduler (Background Process)
Run the engine on an interval to continuously monitor the market and send alerts to Telegram when a specific market regime triggers:
```bash
python main.py
```

### 2. Manual Analysis & CLI Flags
You can run the script manually with various flags:

- **Run once and exit** (no background scheduler):
  ```bash
  python main.py --once
  ```

- **Force all analysis engines** to run regardless of the current market state (good for debugging):
  ```bash
  python main.py --once --force
  ```

- **Demo mode**: See what all the regime detection signals (Black Swan, Top, Breakdown, Bottom) look like when triggered:
  ```bash
  python main.py --demo
  ```

### 3. API & Web Dashboard
BottomSin includes a FastAPI server that provides real-time access to the regime detection states and a web dashboard:

```bash
uvicorn api:app --reload --host 127.0.0.1 --port 8000
```
*(Or simply run `python api.py`)*

**Available Endpoints:**
- `GET /` — Serves the static HTML dashboard.
- `GET /api/regime` — Returns the current market regime status (`?force_refresh=true` to bypass cache).
- `GET /api/global` — Returns global market snapshot, overnight signals, and contagion scores.
- `GET /api/commodities` — Returns commodity snapshot and India impact signal.

## Features
- **🚨 Black Swan Detector:** Monitors VIX spikes and flash crashes to trigger emergency immediate alerts.
- **🔺 Top Detector:** Monitors fundamentals, constituents and technicals to signal when the market is overheated.
- **⚡ Breakdown Detector:** Detects the start of market corrections and crashes.
- **🔻 Bottom Scorer:** Uses Technical, Fundamental, and Sentiment signals to predict the end of a crash or correction so you can safely buy the dip.
