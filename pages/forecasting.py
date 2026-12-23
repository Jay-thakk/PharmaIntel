"""Page 9: Demand Forecasting (Chronological Multi-Model Evaluation)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.analytics.core_metrics import ThresholdConfig
from src.database.connection import create_db_engine, init_schema
from src.forecasting.forecaster import (
    SUPPORTED_HORIZONS,
    build_daily_series,
    run_demand_forecast,
)
from src.utils.data_loader import FilterState, apply_sales_filters
from src.utils.formatters import format_int, format_pct
from src.visualization.theme import COLORS, render_kpi_card, render_page_header, style_plotly_fig


def _persist_forecast_to_db(
    fc_df: pd.DataFrame,
    metrics_row: dict[str, Any],
    scope_level: str,
    horizon_days: int,
    branch_id: str | None = None,
    medicine_id: str | None = None,
) -> bool:
    """Persist forecast rows into SQL `forecast_results` table if local DB exists."""
    db_path = Path("data/pharmaintel.db")
    if not db_path.exists():
        return False
    engine = create_db_engine("sqlite:///data/pharmaintel.db")
    init_schema(engine)
    run_id = datetime.now(timezone.utc).strftime("FC_%Y%m%dT%H%M%SZ")
    out = pd.DataFrame(
        {
            "run_id": run_id,
            "generated_at": datetime.now(timezone.utc),
            "branch_id": branch_id,
            "medicine_id": medicine_id,
            "scope_level": scope_level,
            "horizon_days": horizon_days,
            "forecast_date": pd.to_datetime(fc_df["forecast_date"]).dt.date,
            "model_name": fc_df["model_name"],
            "predicted_qty": fc_df["predicted_qty"],
            "lower_bound_qty": fc_df["lower_bound_qty"],
            "upper_bound_qty": fc_df["upper_bound_qty"],
            "mae": metrics_row.get("mae"),
            "rmse": metrics_row.get("rmse"),
            "wape": metrics_row.get("wape"),
            "mape": metrics_row.get("mape"),
        }
    )
    out.to_sql("forecast_results", con=engine, if_exists="append", index=False)
    return True


def render(bundle: dict[str, Any], filters: FilterState, dark_mode: bool, _thresholds: ThresholdConfig) -> None:
    render_page_header(
        "Demand Forecasting",
        "Chronological multi-model evaluation (Naive, Seasonal Naive, MA, ETS, SARIMA, ML Ridge) with zero future leakage",
    )

    c_sc, c_tg, c_hz, c_sa = st.columns([1.2, 1.8, 1.0, 1.0])
    with c_sc:
        scope = st.selectbox("Forecast Scope", ["Overall Pharmacy", "Category", "Branch", "Medicine"])

    sales_base = apply_sales_filters(bundle["sales"], filters)
    inv_base = bundle["batch_inventory"].loc[bundle["batch_inventory"]["closing_stock"] > 0]
    branch_id_sel: str | None = None
    medicine_id_sel: str | None = None
    scope_code = "OVERALL"

    with c_tg:
        if scope == "Category":
            opts = sorted(bundle["categories"]["category_name"].tolist())
            target = st.selectbox("Select Category", opts)
            sales_sc = sales_base.loc[sales_base["category_name"] == target]
            inv_sc = inv_base.loc[inv_base["category_name"] == target]
            scope_code = "CATEGORY"
        elif scope == "Branch":
            opts = sorted(bundle["branches"]["branch_name"].tolist())
            target = st.selectbox("Select Branch", opts)
            sales_sc = sales_base.loc[sales_base["branch_name"] == target]
            inv_sc = inv_base.loc[inv_base["branch_name"] == target]
            branch_id_sel = str(bundle["branches"].loc[bundle["branches"]["branch_name"] == target, "branch_id"].iloc[0])
            scope_code = "BRANCH"
        elif scope == "Medicine":
            opts = sorted(bundle["medicines"]["medicine_name"].tolist())
            target = st.selectbox("Select Medicine", opts)
            sales_sc = sales_base.loc[sales_base["medicine_name"] == target]
            inv_sc = inv_base.loc[inv_base["medicine_name"] == target]
            medicine_id_sel = str(bundle["medicines"].loc[bundle["medicines"]["medicine_name"] == target, "medicine_id"].iloc[0])
            scope_code = "MEDICINE"
        else:
            st.text_input("Selected Series", value="All Filtered Sales", disabled=True)
            target = "All Filtered Sales"
            sales_sc = sales_base
            inv_sc = inv_base

    with c_hz:
        horizon = st.selectbox("Forecast Horizon (Days)", list(SUPPORTED_HORIZONS), index=1)
    with c_sa:
        include_sarima = st.checkbox("Include SARIMA", value=True, help="Slower (~2s), captures weekly ARIMA dynamics")

    current_stock = float(inv_sc["closing_stock"].sum()) if len(inv_sc) > 0 else 0.0
    daily_s = build_daily_series(sales_sc)

    with st.spinner("Evaluating forecasting models chronologically..."):
        res = run_demand_forecast(
            daily_s,
            horizon_days=int(horizon),
            include_sarima=include_sarima,
            current_stock=current_stock,
        )

    if not res.sufficient_data:
        st.warning(f"⚠️ {res.warning_message}")
        return

    best_row = res.model_metrics_df.iloc[0].to_dict()
    k1, k2, k3, k4, k5 = st.columns(5)
    with k1:
        render_kpi_card("Selected Best Model", res.selected_model, help_text=f"Train: {res.train_days}d | Test: {res.test_days}d", tone="accent")
    with k2:
        render_kpi_card(f"{horizon}d Forecast Demand", format_int(res.total_forecast_qty) + " units", tone="neutral")
    with k3:
        g = res.expected_growth_pct
        render_kpi_card("Expected Growth", format_pct(g, signed=True) if g is not None else "N/A", help_text="vs recent equivalent window", tone="success" if (g or 0) >= 0 else "warning")
    with k4:
        render_kpi_card("Holdout WAPE", f"{best_row['wape']:.2f}%" if best_row["wape"] is not None else "N/A", help_text=f"RMSE: {best_row['rmse']:.2f}", tone="success")
    with k5:
        render_kpi_card("Rec. Purchase Qty", format_int(res.recommended_purchase_qty) + " units", help_text=f"Current live stock: {format_int(current_stock)}", tone="warning" if (res.recommended_purchase_qty or 0) > 0 else "success")

    # Main History + Forecast Plot with Shaded 95% Uncertainty Band
    hist_tail = res.history_df.tail(120)
    fc = res.forecast_df
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=hist_tail["date"], y=hist_tail["actual_qty"], name="Historical Demand", line=dict(color=COLORS["primary"], width=1.8)))
    fig.add_trace(go.Scatter(x=fc["forecast_date"], y=fc["upper_bound_qty"], mode="lines", line=dict(width=0), showlegend=False))
    fig.add_trace(go.Scatter(
        x=fc["forecast_date"],
        y=fc["lower_bound_qty"],
        mode="lines",
        line=dict(width=0),
        fill="tonexty",
        fillcolor="rgba(13, 148, 136, 0.18)",
        name="95% Uncertainty Band",
    ))
    fig.add_trace(go.Scatter(x=fc["forecast_date"], y=fc["predicted_qty"], name=f"Forecast ({res.selected_model})", line=dict(color=COLORS["accent"], width=2.6)))
    fig.update_layout(title=f"{target} — Historical Demand & {horizon}-Day Forecast (Units/Day)", yaxis_title="Units Sold")
    st.plotly_chart(style_plotly_fig(fig, dark_mode, 370), width="stretch")

    col1, col2 = st.columns([1.15, 1.0])
    with col1:
        st.subheader("Chronological Holdout Backtest")
        tc = res.test_comparison_df
        fig_bt = go.Figure()
        fig_bt.add_trace(go.Scatter(x=tc["date"], y=tc["actual"], name="Actual (Holdout)", line=dict(color=COLORS["primary"], width=2.0)))
        fig_bt.add_trace(go.Scatter(x=tc["date"], y=tc[res.selected_model], name=f"Predicted ({res.selected_model})", line=dict(color=COLORS["accent"], dash="dash", width=2.2)))
        fig_bt.update_layout(title=f"Out-of-Sample Accuracy (Last {res.test_days} Days)", yaxis_title="Units")
        st.plotly_chart(style_plotly_fig(fig_bt, dark_mode, 320), width="stretch")

    with col2:
        st.subheader("Model Comparison (Sorted by WAPE)")
        disp = res.model_metrics_df.copy()
        disp["mape"] = disp["mape"].apply(lambda v: f"{v:.2f}%" if pd.notna(v) else "N/A (zeros present)")
        disp["wape"] = disp["wape"].apply(lambda v: f"{v:.2f}%" if pd.notna(v) else "N/A")
        st.dataframe(disp.rename(columns={"model_name": "Model", "mae": "MAE", "rmse": "RMSE", "wape": "WAPE", "mape": "MAPE"}), width="stretch", hide_index=True)
        st.caption(
            "**Methodology:** Models are trained strictly on older days (`train`) and evaluated on the newest holdout block (`test`). "
            "No future values leak into lag features. `MAPE` is marked `N/A` whenever the holdout contains zero-sales days (division by zero)."
        )

    bcol1, bcol2 = st.columns([1, 3])
    with bcol1:
        if st.button("Save Forecast to Database", type="primary"):
            ok = _persist_forecast_to_db(fc, best_row, scope_code, int(horizon), branch_id_sel, medicine_id_sel)
            if ok:
                st.success(f"Saved {len(fc)} daily forecast rows to `forecast_results`!")
            else:
                st.info("Local database `data/pharmaintel.db` not found; run Phase 4 loader first to persist forecasts.")
    with bcol2:
        st.download_button(
            "Download Forecast CSV",
            data=fc.to_csv(index=False).encode("utf-8"),
            file_name=f"pharmaintel_forecast_{scope_code.lower()}_{horizon}d.csv",
            mime="text/csv",
        )
