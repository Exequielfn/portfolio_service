import numpy as np
import pandas as pd
from scipy.optimize import minimize

TRADING_DAYS = 252


def load_returns(csv_path) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    if "Date" in df.columns:
        df["Date"] = pd.to_datetime(df["Date"])
        df = df.set_index("Date")
    else:
        df.iloc[:, 0] = pd.to_datetime(df.iloc[:, 0])
        df = df.set_index(df.columns[0])
    df = df.apply(pd.to_numeric, errors="coerce").dropna(how="all")
    # drop columns that are entirely NaN
    df = df.dropna(axis=1, how="all")
    if df.empty or df.shape[1] == 0:
        raise ValueError("Returns CSV has no usable data")
    # fill any remaining small gaps per-column with 0 return (conservative) is risky;
    # instead drop rows with NaN to keep covariance consistent.
    df = df.dropna(axis=0, how="any")
    if len(df) < 2:
        raise ValueError("Need at least 2 return rows to compute covariance")
    return df


def optimize_portfolio(returns: pd.DataFrame, risk_level: float, max_weight: float, rf: float = 0.0) -> dict:
    if risk_level <= 0:
        raise ValueError("Risk_level must be > 0")
    if max_weight <= 0:
        raise ValueError("max_weight must be > 0")
    if max_weight > 1:
        max_weight = 1.0

    tickers = list(returns.columns)
    n = len(tickers)
    if n == 0:
        raise ValueError("No assets in returns data")
    if max_weight * n < 1 - 1e-9:
        raise ValueError(
            f"Infeasible: max_weight={max_weight} across {n} assets cannot sum to 1"
        )

    mu = returns.mean().values * TRADING_DAYS
    cov = returns.cov().values * TRADING_DAYS

    def port_return(w):
        return float(w @ mu)

    def port_vol(w):
        return float(np.sqrt(w @ cov @ w))

    def neg_return(w):
        return -port_return(w)

    constraints = [
        {"type": "eq", "fun": lambda w: np.sum(w) - 1.0},
        {"type": "ineq", "fun": lambda w: risk_level - port_vol(w)},
    ]
    bounds = [(0.0, max_weight)] * n
    x0 = np.full(n, 1.0 / n)

    # If equal weight violates max_weight, project to feasible start
    if max_weight < 1.0 / n:
        x0 = np.full(n, max_weight)
    x0 = x0 / x0.sum()

    result = minimize(
        neg_return,
        x0,
        method="SLSQP",
        bounds=bounds,
        constraints=constraints,
        options={"maxiter": 2000, "ftol": 1e-12},
    )

    if not result.success:
        # Try a second start from min-variance direction (risk-feasible) if possible
        min_var = minimize(
            lambda w: w @ cov @ w,
            x0,
            method="SLSQP",
            bounds=bounds,
            constraints=[{"type": "eq", "fun": lambda w: np.sum(w) - 1.0}],
            options={"maxiter": 2000, "ftol": 1e-12},
        )
        if min_var.success:
            min_vol = port_vol(min_var.x)
            if min_vol > risk_level + 1e-6:
                raise ValueError(
                    f"Infeasible: minimum achievable volatility is {min_vol:.6f} "
                    f"but Risk_level is {risk_level:.6f}"
                )
            result = minimize(
                neg_return,
                min_var.x,
                method="SLSQP",
                bounds=bounds,
                constraints=constraints,
                options={"maxiter": 2000, "ftol": 1e-12},
            )

    if not result.success:
        # final feasibility check to give a clear error
        best = result.x if result.x is not None else x0
        vol = port_vol(best)
        if vol > risk_level + 1e-4:
            raise ValueError(
                f"Optimization could not satisfy Risk_level={risk_level}. "
                f"Best found volatility={vol:.6f}. Try increasing Risk_level."
            )
        # if it's close enough, accept
        if abs(np.sum(best) - 1.0) > 1e-3:
            raise ValueError(f"Optimization failed: {result.message}")

    w = np.clip(result.x, 0.0, max_weight)
    w = w / w.sum()  # normalize tiny numerical drift

    ann_return = port_return(w)
    ann_vol = port_vol(w)
    sharpe = (ann_return - rf) / ann_vol if ann_vol > 0 else 0.0

    if ann_vol > risk_level + 1e-4:
        raise ValueError(
            f"Optimization result exceeds Risk_level: volatility={ann_vol:.6f} > {risk_level:.6f}"
        )

    weights = {ticker: round(float(weight), 8) for ticker, weight in zip(tickers, w)}
    # clean tiny negatives/float noise for readability
    weights = {k: (0.0 if abs(v) < 1e-10 else v) for k, v in weights.items()}

    return {
        "weights": weights,
        "expected_annual_return": round(ann_return, 8),
        "annual_volatility": round(ann_vol, 8),
        "sharpe_ratio": round(sharpe, 8),
        "risk_level": risk_level,
        "max_weight": max_weight,
        "n_assets": n,
    }


if __name__ == "__main__":
    # Self-check: runs against the bundled YTD 2026 returns CSV.
    import os

    here = os.path.dirname(os.path.abspath(__file__))
    csv = os.path.join(here, "ytd_2026_daily_returns.csv")
    rets = load_returns(csv)

    # feasible case
    res = optimize_portfolio(rets, risk_level=0.20, max_weight=0.30)
    ws = list(res["weights"].values())
    assert abs(sum(ws) - 1.0) < 1e-6, f"weights sum {sum(ws)}"
    assert all(0 <= w <= 0.30 + 1e-6 for w in ws), "weight bounds violated"
    assert res["annual_volatility"] <= 0.20 + 1e-4, "vol cap violated"
    assert res["n_assets"] == len(rets.columns)
    print("feasible ok:", {k: res[k] for k in ("expected_annual_return", "annual_volatility", "sharpe_ratio")})

    # infeasible case: risk too low
    try:
        optimize_portfolio(rets, risk_level=0.0001, max_weight=0.30)
        raise SystemExit("expected infeasible error")
    except ValueError as e:
        print("infeasible ok:", e)

    # infeasible case: max_weight too tight
    try:
        optimize_portfolio(rets, risk_level=0.20, max_weight=0.05)
        raise SystemExit("expected infeasible error")
    except ValueError as e:
        print("infeasible ok:", e)
