import io
import os

from fastapi import FastAPI, File, Form, HTTPException, UploadFile

try:
    from optimizer import load_returns, optimize_portfolio
except ImportError:
    from .optimizer import load_returns, optimize_portfolio

app = FastAPI(title="Portfolio Optimizer")

DEFAULT_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ytd_2026_daily_returns.csv")


@app.get("/")
def root():
    return {
        "service": "Portfolio Optimizer",
        "docs": "/docs",
        "health": "/health",
        "optimize": "POST /optimize-portfolio",
    }


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/optimize-portfolio")
async def optimize_portfolio_endpoint(
    Risk_level: float = Form(...),
    max_weight: float = Form(...),
    file: UploadFile | None = File(None),
):
    try:
        if file is not None and file.filename:
            contents = await file.read()
            if not contents:
                raise ValueError("Uploaded file is empty")
            returns = load_returns(io.BytesIO(contents))
        else:
            if not os.path.exists(DEFAULT_CSV):
                raise ValueError(f"Default data file not found: {DEFAULT_CSV}")
            returns = load_returns(DEFAULT_CSV)

        return optimize_portfolio(returns, risk_level=Risk_level, max_weight=max_weight, rf=0.0)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to optimize: {e}")
