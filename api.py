import os
from fastapi import FastAPI, BackgroundTasks, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from typing import Optional

from main import BottomSin
from config.settings import BASE_DIR
from data.models.market_data import init_db

app = FastAPI(title="BottomSin API")

# Setup CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Ensure database is initialized
init_db()

# Initialize the engine (instantiating might take a moment, but it's okay for startup)
engine = BottomSin(force_all=True)

# Cache for the latest result so we don't spam APIs on every refresh
latest_result_cache = {}

import numpy as np

def clean_data(obj):
    """Recursively convert numpy data types to native python types for JSON serialization."""
    if isinstance(obj, dict):
        return {k: clean_data(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [clean_data(v) for v in obj]
    elif isinstance(obj, np.bool_):
        return bool(obj)
    elif isinstance(obj, np.integer):
        return int(obj)
    elif isinstance(obj, np.floating):
        return float(obj)
    elif isinstance(obj, pd.Series):
        return obj.to_list()
    elif isinstance(obj, pd.DataFrame):
        return obj.to_dict(orient="records")
    return obj

import pandas as pd

@app.get("/api/regime")
async def get_regime(force_refresh: bool = Query(False, description="Force a new calculation bypassing cache")):
    """
    Fetch the current market regime. 
    Uses force_refresh to fetch new data, otherwise returns cached data if available.
    """
    global latest_result_cache
    if force_refresh or not latest_result_cache:
        # Run full analysis
        result = engine.run()
        if "error" in result:
            return JSONResponse(status_code=500, content={"error": result["error"]})
        latest_result_cache = clean_data(result)

    return latest_result_cache

@app.get("/api/global")
async def get_global():
    """
    Fetch global market snapshot, overnight signal, and commodities.
    Uses the engine's shared GlobalFetcher (cached for 5 min).
    """
    snapshot = engine.global_fetcher.get_global_snapshot()
    overnight = engine.global_fetcher.get_overnight_signal()
    contagion = engine.global_fetcher.get_contagion_score()
    commodities = engine.global_fetcher.get_commodity_snapshot()

    return clean_data({
        "snapshot": snapshot,
        "overnight": overnight,
        "contagion": contagion,
        "commodities": commodities,
    })

@app.get("/api/commodities")
async def get_commodities():
    """Fetch commodity prices and India impact signal."""
    commodities = engine.global_fetcher.get_commodity_snapshot()
    return clean_data(commodities)


# Ensure static folder exists
static_dir = os.path.join(BASE_DIR, "static")
os.makedirs(static_dir, exist_ok=True)

# Serve the static files
app.mount("/static", StaticFiles(directory=static_dir), name="static")

@app.get("/", response_class=HTMLResponse)
async def read_index():
    with open(os.path.join(static_dir, "index.html"), "r") as f:
        return f.read()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("api:app", host="127.0.0.1", port=8000, reload=True)
