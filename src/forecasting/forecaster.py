"""Phase 7 Multi-Model Demand Forecasting Engine for PharmaIntel.

Supports 7, 30, 60, and 90-day horizons across Overall, Category, Branch,
and Individual Medicine time series.

Strict time-series discipline:
- Chronological train/test split (ZERO random shuffling, ZERO future leakage).
- Models compared: Naive, Seasonal Naive (lag 7), Moving Average (7d),
  Holt-Winters Exponential Smoothing, SARIMA, and ML Ridge Regression
  (recursive multi-step with strictly causal lag/rolling/calendar features).
- Metrics: MAE, RMSE, WAPE, and MAPE (reported ONLY when all actuals > 0).
- Clear warning returned when historical data is insufficient.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX

SUPPORTED_HORIZONS: tuple[int, ...] = (7, 30, 60, 90)
MIN_HISTORY_DAYS = 42


@dataclass
class ForecastOutput:
    """Structured result returned by `run_demand_forecast()`."""

    sufficient_data: bool
    warning_message: str | None = None
    horizon_days: int = 30
    selected_model: str = ""
    history_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    test_comparison_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    model_metrics_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    forecast_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    expected_growth_pct: float | None = None
    total_forecast_qty: float = 0.0
    recent_period_qty: float = 0.0
    recommended_purchase_qty: int | None = None
    train_days: int = 0
    test_days: int = 0


def build_daily_series(sales_df: pd.DataFrame) -> pd.Series:
    """Convert sales lines into a continuous daily quantity Series (0-filled)."""
    if len(sales_df) == 0:
        return pd.Series(dtype="float64")
    grouped = (
        sales_df.groupby(pd.to_datetime(sales_df["transaction_date"]).dt.normalize())["quantity"]
        .sum()
        .astype("float64")
    )
    idx = pd.date_range(grouped.index.min(), grouped.index.max(), freq="D")
    return grouped.reindex(idx, fill_value=0.0)


def compute_forecast_metrics(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float | None]:
    """Compute MAE, RMSE, WAPE (%), and mathematically valid MAPE (%)."""
    y_true = np.asarray(actual, dtype="float64")
    y_pred = np.maximum(np.asarray(predicted, dtype="float64"), 0.0)
    err = y_true - y_pred
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(np.square(err))))
    denom = float(np.sum(np.abs(y_true)))
    wape = float(np.sum(np.abs(err)) / denom * 100.0) if denom > 0 else None
    # MAPE is undefined when any actual is zero; report None transparently
    if np.all(y_true > 0):
        mape: float | None = float(np.mean(np.abs(err / y_true)) * 100.0)
    else:
        mape = None
    return {
        "mae": round(mae, 3),
        "rmse": round(rmse, 3),
        "wape": round(wape, 2) if wape is not None else None,
        "mape": round(mape, 2) if mape is not None else None,
    }


def _forecast_naive(train: np.ndarray, steps: int) -> np.ndarray:
    return np.full(steps, max(float(train[-1]), 0.0), dtype="float64")


def _forecast_seasonal_naive(train: np.ndarray, steps: int, season: int = 7) -> np.ndarray:
    tail = train[-season:] if len(train) >= season else train
    reps = int(np.ceil(steps / len(tail)))
    return np.maximum(np.tile(tail, reps)[:steps], 0.0)


def _forecast_moving_average(train: np.ndarray, steps: int, window: int = 7) -> np.ndarray:
    w = min(window, len(train))
    return np.full(steps, max(float(np.mean(train[-w:])), 0.0), dtype="float64")


def _forecast_ets(train: np.ndarray, steps: int) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if len(train) >= 28:
            model = ExponentialSmoothing(
                train,
                trend="add",
                seasonal="add",
                seasonal_periods=7,
                initialization_method="estimated",
            ).fit(optimized=True)
        else:
            model = ExponentialSmoothing(train, trend="add", seasonal=None).fit(optimized=True)
        preds = np.asarray(model.forecast(steps), dtype="float64")
    return np.maximum(np.nan_to_num(preds, nan=float(np.mean(train[-7:]))), 0.0)


def _forecast_sarima(train: np.ndarray, steps: int) -> np.ndarray:
    # Keep recent window bounded for interactive dashboard responsiveness
    window = train[-365:] if len(train) > 365 else train
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if len(window) >= 60:
            order, s_order = (1, 1, 1), (1, 0, 1, 7)
        else:
            order, s_order = (1, 1, 0), (0, 0, 0, 0)
        fit = SARIMAX(
            window,
            order=order,
            seasonal_order=s_order,
            enforce_stationarity=False,
            enforce_invertibility=False,
        ).fit(disp=False, maxiter=40)
        preds = np.asarray(fit.forecast(steps=steps), dtype="float64")
    return np.maximum(np.nan_to_num(preds, nan=float(np.mean(train[-7:]))), 0.0)


def _build_ml_features(values: list[float], idx_pos: int, dow: int) -> list[float]:
    """Build strictly causal lag, rolling, and cyclical day-of-week features."""
    lag1 = values[idx_pos - 1]
    lag7 = values[idx_pos - 7] if idx_pos >= 7 else lag1
    lag14 = values[idx_pos - 14] if idx_pos >= 14 else lag7
    start7 = max(0, idx_pos - 7)
    roll7 = float(np.mean(values[start7:idx_pos]))
    start28 = max(0, idx_pos - 28)
    roll28 = float(np.mean(values[start28:idx_pos]))
    return [
        lag1,
        lag7,
        lag14,
        roll7,
        roll28,
        float(np.sin(2.0 * np.pi * dow / 7.0)),
        float(np.cos(2.0 * np.pi * dow / 7.0)),
    ]


def _forecast_ml_ridge(train_series: pd.Series, steps: int) -> np.ndarray:
    """Train causal Ridge Regression on past lags and forecast recursively step-by-step."""
    vals = train_series.values.astype("float64").tolist()
    dates = train_series.index
    min_lag = 14
    X_list: list[list[float]] = []
    y_list: list[float] = []
    for i in range(min_lag, len(vals)):
        X_list.append(_build_ml_features(vals, i, int(dates[i].dayofweek)))
        y_list.append(vals[i])

    model = Ridge(alpha=10.0)
    model.fit(np.asarray(X_list), np.asarray(y_list))

    # Recursive multi-step forecast (each prediction becomes lag for subsequent steps)
    history = list(vals)
    last_date = dates[-1]
    preds: list[float] = []
    for h in range(1, steps + 1):
        fut_date = last_date + timedelta(days=h)
        feats = _build_ml_features(history, len(history), int(fut_date.dayofweek))
        p = max(float(model.predict(np.asarray([feats]))[0]), 0.0)
        preds.append(p)
        history.append(p)
    return np.asarray(preds, dtype="float64")


def _fit_and_predict(model_name: str, train_series: pd.Series, steps: int) -> np.ndarray:
    arr = train_series.values.astype("float64")
    if model_name == "Naive":
        return _forecast_naive(arr, steps)
    if model_name == "Seasonal Naive (7d)":
        return _forecast_seasonal_naive(arr, steps, season=7)
    if model_name == "Moving Average (7d)":
        return _forecast_moving_average(arr, steps, window=7)
    if model_name == "Exponential Smoothing (ETS)":
        return _forecast_ets(arr, steps)
    if model_name == "SARIMA":
        return _forecast_sarima(arr, steps)
    if model_name == "ML Ridge Regression":
        return _forecast_ml_ridge(train_series, steps)
    raise ValueError(f"Unknown model: {model_name}")


def run_demand_forecast(
    daily_series: pd.Series,
    horizon_days: int = 30,
    test_days: int | None = None,
    include_sarima: bool = True,
    current_stock: float | None = None,
    safety_stock: float = 0.0,
) -> ForecastOutput:
    """Evaluate candidate models chronologically, select the best, and forecast forward."""
    if horizon_days not in SUPPORTED_HORIZONS:
        raise ValueError(f"horizon_days must be one of {SUPPORTED_HORIZONS}, got {horizon_days}")

    series = daily_series.sort_index().astype("float64")
    if len(series) < MIN_HISTORY_DAYS or float(series.sum()) <= 0:
        return ForecastOutput(
            sufficient_data=False,
            warning_message=(
                f"Insufficient historical data ({len(series)} days, total units={float(series.sum()):.0f}). "
                f"At least {MIN_HISTORY_DAYS} days with positive sales are required for reliable forecasting."
            ),
            horizon_days=horizon_days,
        )

    # Chronological holdout split (default: min(horizon, 25% of history, 90 days), floor 14)
    if test_days is None:
        holdout = max(14, min(horizon_days, int(len(series) * 0.25), 90))
    else:
        holdout = max(7, min(test_days, len(series) - 28))

    train = series.iloc[:-holdout]
    test = series.iloc[-holdout:]

    candidates = [
        "Naive",
        "Seasonal Naive (7d)",
        "Moving Average (7d)",
        "Exponential Smoothing (ETS)",
        "ML Ridge Regression",
    ]
    if include_sarima and len(train) >= 60:
        candidates.append("SARIMA")

    metric_rows: list[dict[str, Any]] = []
    test_preds: dict[str, np.ndarray] = {}

    for name in candidates:
        try:
            preds = _fit_and_predict(name, train, len(test))
            m = compute_forecast_metrics(test.values, preds)
            test_preds[name] = preds
            metric_rows.append({"model_name": name, **m})
        except Exception:
            continue

    if not metric_rows:
        return ForecastOutput(
            sufficient_data=False,
            warning_message="All forecasting models failed to converge on this series.",
            horizon_days=horizon_days,
        )

    metrics_df = pd.DataFrame(metric_rows)
    metrics_df["sort_wape"] = metrics_df["wape"].fillna(np.inf)
    metrics_df = metrics_df.sort_values(["sort_wape", "rmse"]).drop(columns=["sort_wape"]).reset_index(drop=True)
    best_model = str(metrics_df.iloc[0]["model_name"])
    best_rmse = float(metrics_df.iloc[0]["rmse"])

    # Test comparison frame
    comp_df = pd.DataFrame({"date": test.index, "actual": test.values})
    for name, arr in test_preds.items():
        comp_df[name] = np.round(arr, 2)

    # Refit winning model on FULL series for forward forecast
    future_preds = _fit_and_predict(best_model, series, horizon_days)
    future_dates = pd.date_range(series.index[-1] + timedelta(days=1), periods=horizon_days, freq="D")

    # Residual-based uncertainty band expanding gently with horizon
    horizon_scale = np.sqrt(1.0 + np.arange(horizon_days) / max(horizon_days, 1))
    margin = 1.96 * best_rmse * horizon_scale
    lower = np.maximum(future_preds - margin, 0.0)
    upper = future_preds + margin

    forecast_df = pd.DataFrame(
        {
            "forecast_date": future_dates,
            "predicted_qty": np.round(future_preds, 2),
            "lower_bound_qty": np.round(lower, 2),
            "upper_bound_qty": np.round(upper, 2),
            "model_name": best_model,
        }
    )

    total_fc = float(future_preds.sum())
    recent_window = min(horizon_days, len(series))
    recent_qty = float(series.iloc[-recent_window:].sum())
    # Scale recent window proportionally if history < horizon
    if recent_window < horizon_days and recent_window > 0:
        recent_qty = recent_qty * (horizon_days / recent_window)
    growth_pct = round((total_fc - recent_qty) / recent_qty * 100.0, 2) if recent_qty > 0 else None

    rec_purchase = None
    if current_stock is not None:
        rec_purchase = int(max(0, round(total_fc + safety_stock - current_stock)))

    hist_df = pd.DataFrame({"date": series.index, "actual_qty": series.values})

    return ForecastOutput(
        sufficient_data=True,
        horizon_days=horizon_days,
        selected_model=best_model,
        history_df=hist_df,
        test_comparison_df=comp_df,
        model_metrics_df=metrics_df,
        forecast_df=forecast_df,
        expected_growth_pct=growth_pct,
        total_forecast_qty=round(total_fc, 2),
        recent_period_qty=round(recent_qty, 2),
        recommended_purchase_qty=rec_purchase,
        train_days=len(train),
        test_days=len(test),
    )
