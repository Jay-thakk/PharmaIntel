"""Phase 8 Automated Rule-Based Business Intelligence Recommendation Engine.

Generates transparent, auditable pharmacy business recommendations STRICTLY
from live calculated metrics — zero hardcoded values, zero random numbers.

Severity levels:
    Critical | High | Medium | Low | Informational
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from src.analytics.advanced_metrics import (
    compute_price_inflation_alerts,
    compute_product_performance,
    compute_supplier_analytics,
)
from src.analytics.core_metrics import (
    ThresholdConfig,
    build_expiry_table,
    compute_product_inventory_health,
)
from src.optimization.inventory_opt import OptimizationParams, compute_inventory_optimization_plan
from src.utils.formatters import format_inr

SEVERITY_ORDER: dict[str, int] = {
    "Critical": 0,
    "High": 1,
    "Medium": 2,
    "Low": 3,
    "Informational": 4,
}


@dataclass(frozen=True)
class Recommendation:
    """Single actionable BI recommendation generated from real data."""

    rule_id: str
    domain: str
    title: str
    severity: str
    problem: str
    supporting_data: str
    financial_impact_inr: float | None
    recommended_action: str
    generated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def generate_recommendations(
    medicines_df: pd.DataFrame,
    categories_df: pd.DataFrame,
    suppliers_df: pd.DataFrame,
    batches_df: pd.DataFrame,
    purchases_df: pd.DataFrame,
    sales_df: pd.DataFrame,
    batch_inv_df: pd.DataFrame,
    write_offs_df: pd.DataFrame,
    analysis_date: pd.Timestamp,
    thresholds: ThresholdConfig = ThresholdConfig(),
    opt_params: OptimizationParams = OptimizationParams(),
) -> list[Recommendation]:
    """Evaluate all transparent BI rules against active filtered data."""
    recs: list[Recommendation] = []
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    if len(sales_df) == 0 and len(batch_inv_df) == 0:
        return recs

    # 1. Batch-level Expiry Exposure Rules
    live_inv = batch_inv_df.loc[batch_inv_df["closing_stock"] > 0]
    if len(live_inv) > 0:
        exp_df = build_expiry_table(live_inv, analysis_date)

        # Rule EXP-01: Already expired stock still on-hand
        already_exp = exp_df.loc[exp_df["days_remaining"] <= 0]
        if len(already_exp) > 0:
            val = float(already_exp["value_at_risk_inr"].sum())
            units = int(already_exp["closing_stock"].sum())
            recs.append(
                Recommendation(
                    rule_id="EXP-01",
                    domain="Expiry & Safety",
                    title=f"{len(already_exp)} batch-branch lots ({units:,} units) are already expired",
                    severity="Critical",
                    problem="Expired medicines remain recorded in active stock balances.",
                    supporting_data=f"Affected lots: {len(already_exp):,} | Units: {units:,} | Value at cost: {format_inr(val)}.",
                    financial_impact_inr=round(val, 2),
                    recommended_action="Immediately quarantine and write off expired stock. NEVER sell or dispense expired medicines; evaluate eligible supplier credit notes.",
                    generated_at=now_iso,
                )
            )

        # Rule EXP-02: Near expiry within 30 days
        exp_30 = exp_df.loc[exp_df["days_remaining"].between(1, 30)]
        if len(exp_30) > 0:
            val30 = float(exp_30["value_at_risk_inr"].sum())
            units30 = int(exp_30["closing_stock"].sum())
            top_med = exp_30.groupby("medicine_name")["value_at_risk_inr"].sum().idxmax() if "medicine_name" in exp_30.columns else "Top lot"
            recs.append(
                Recommendation(
                    rule_id="EXP-02",
                    domain="Expiry & Safety",
                    title=f"Inventory worth {format_inr(val30, compact=True)} expires within 30 days",
                    severity="Critical" if val30 >= 25_000 else "High",
                    problem="Short-dated stock faces imminent write-off risk if not moved or returned promptly.",
                    supporting_data=f"{len(exp_30):,} branch-batch lots ({units30:,} units) expiring in 1–30 days. Largest exposure: {top_med}.",
                    financial_impact_inr=round(val30, 2),
                    recommended_action="Enforce strict FEFO dispensing, transfer near-expiry lots to higher-velocity branches where permitted, and contact suppliers about return eligibility.",
                    generated_at=now_iso,
                )
            )

        # Rule EXP-03: Near expiry 31–90 days
        exp_90 = exp_df.loc[exp_df["days_remaining"].between(31, 90)]
        if len(exp_90) > 0:
            val90 = float(exp_90["value_at_risk_inr"].sum())
            units90 = int(exp_90["closing_stock"].sum())
            recs.append(
                Recommendation(
                    rule_id="EXP-03",
                    domain="Expiry & Safety",
                    title=f"Inventory worth {format_inr(val90, compact=True)} expires in 31–90 days",
                    severity="High" if val90 >= 100_000 else "Medium",
                    problem="Mid-window expiry exposure requires proactive stock rotation before reaching critical 30-day risk.",
                    supporting_data=f"{len(exp_90):,} branch-batch lots ({units90:,} units) in the 31–90 day window.",
                    financial_impact_inr=round(val90, 2),
                    recommended_action="Audit replenishment plans for affected medicines, pause early reorders, and prioritize FEFO shelf placement.",
                    generated_at=now_iso,
                )
            )

    # Rule EXP-04: Historical recorded expiry write-offs
    if len(write_offs_df) > 0:
        wo_val = float(write_offs_df["expired_value_inr"].sum())
        wo_units = int(write_offs_df["expired_qty"].sum())
        pur_total = float(purchases_df["total_cost"].sum()) if len(purchases_df) > 0 else 0.0
        loss_pct = (wo_val / pur_total * 100.0) if pur_total > 0 else 0.0
        if wo_val > 0:
            recs.append(
                Recommendation(
                    rule_id="EXP-04",
                    domain="Expiry & Safety",
                    title=f"Recorded expiry write-offs total {format_inr(wo_val, compact=True)}",
                    severity="High" if loss_pct >= 1.0 else "Medium",
                    problem="Historical batches expired unsold, directly eroding pharmacy gross margin.",
                    supporting_data=f"{wo_units:,} units written off ({loss_pct:.2f}% of procurement spend in window).",
                    financial_impact_inr=round(wo_val, 2),
                    recommended_action="Reduce order lot sizes (MOQs) on slow movers and negotiate longer minimum remaining shelf life with suppliers.",
                    generated_at=now_iso,
                )
            )

    # 2. Inventory Health & Replenishment Optimization Rules
    if len(sales_df) > 0:
        dmin = pd.to_datetime(sales_df["transaction_date"]).min()
        dmax = pd.to_datetime(sales_df["transaction_date"]).max()
        period_days = max(int((dmax - dmin).days) + 1, 1)

        health = compute_product_inventory_health(
            medicines_df, sales_df, batch_inv_df, analysis_date, thresholds=thresholds, period_days=period_days
        )
        opt_plan = compute_inventory_optimization_plan(
            medicines_df, categories_df, sales_df, batch_inv_df, analysis_date, params=opt_params
        )

        # Rule INV-01: Out-of-stock products
        oos = health.loc[health["stock_status"] == "Out of Stock"]
        if len(oos) > 0:
            monthly_rev_risk = float(oos["net_revenue_inr"].sum()) / max(period_days / 30.4375, 1.0)
            recs.append(
                Recommendation(
                    rule_id="INV-01",
                    domain="Stockout & Reorder",
                    title=f"{len(oos)} products are currently out of stock",
                    severity="Critical" if len(oos) >= 10 else "High",
                    problem="Zero live inventory causes lost sales and weakens customer retention.",
                    supporting_data=f"OOS SKUs: {len(oos)} of {len(health)} | Est. monthly revenue at risk: {format_inr(monthly_rev_risk, compact=True)}.",
                    financial_impact_inr=round(monthly_rev_risk, 2),
                    recommended_action="Prioritize emergency replenishment for high-velocity OOS items and verify whether supplier delays caused stockouts.",
                    generated_at=now_iso,
                )
            )

        # Rule INV-02: Below Reorder Point (ROP)
        below_rop = opt_plan.loc[opt_plan["stockout_risk"]]
        if len(below_rop) > 0:
            order_val = float((below_rop["suggested_order_qty"] * below_rop["avg_unit_cost"]).sum())
            recs.append(
                Recommendation(
                    rule_id="INV-02",
                    domain="Stockout & Reorder",
                    title=f"{len(below_rop)} products are at or below their Reorder Point",
                    severity="High",
                    problem="Current stock is insufficient to safely cover lead-time demand plus safety stock.",
                    supporting_data=(
                        f"{len(below_rop)} SKUs below ROP (service level {opt_params.service_level_pct:.0f}%, "
                        f"lead time {opt_params.lead_time_days:.0f}d). Estimated PO value: {format_inr(order_val, compact=True)}."
                    ),
                    financial_impact_inr=round(order_val, 2),
                    recommended_action="Review and issue purchase orders using the downloadable Restocking Plan on the Inventory Optimization page.",
                    generated_at=now_iso,
                )
            )

        # Rule INV-03: Dead stock (no sales >= N days)
        dead = health.loc[health["stock_status"] == "Dead Stock"]
        if len(dead) > 0:
            dead_val = float(dead["inventory_value_inr"].sum())
            recs.append(
                Recommendation(
                    rule_id="INV-03",
                    domain="Inventory Capital",
                    title=f"{len(dead)} products show no sales in the last {thresholds.dead_stock_no_sale_days}+ days",
                    severity="Medium",
                    problem="Working capital is tied up in non-moving stock vulnerable to eventual expiry.",
                    supporting_data=f"Dead-stock SKUs: {len(dead)} | Tied-up capital (at cost): {format_inr(dead_val)}.",
                    financial_impact_inr=round(dead_val, 2),
                    recommended_action="Freeze replenishment, check branch transfer opportunities, and review supplier return clauses before expiry.",
                    generated_at=now_iso,
                )
            )

        # Rule INV-04: Overstocked inventory
        over = health.loc[health["stock_status"] == "Overstocked"]
        if len(over) > 0:
            over_val = float(over["inventory_value_inr"].sum())
            recs.append(
                Recommendation(
                    rule_id="INV-04",
                    domain="Inventory Capital",
                    title=f"{len(over)} products exceed {thresholds.overstock_days} days of inventory cover",
                    severity="Medium",
                    problem="Excess stock increases holding costs and raises shelf-life expiry exposure.",
                    supporting_data=f"Overstocked SKUs: {len(over)} | Total stock value: {format_inr(over_val, compact=True)}.",
                    financial_impact_inr=round(over_val, 2),
                    recommended_action="Temporarily reduce order quantities or pause reorders until stock drops back into the target cover band.",
                    generated_at=now_iso,
                )
            )

        # Rule INV-05: Expiry-overlap risk
        exp_ov = opt_plan.loc[opt_plan["expiry_overlap_risk"]]
        if len(exp_ov) > 0:
            recs.append(
                Recommendation(
                    rule_id="INV-05",
                    domain="Expiry & Safety",
                    title=f"{len(exp_ov)} products combine high stock cover (>30d) with batches expiring ≤90d",
                    severity="High",
                    problem="Fresh purchases arriving before short-dated lots clear will push existing inventory into expiry.",
                    supporting_data=f"Examples: {', '.join(exp_ov['medicine_name'].head(3).tolist())}.",
                    financial_impact_inr=round(float(exp_ov["inventory_value_inr"].sum()), 2),
                    recommended_action="Hold new POs on flagged SKUs and clear short-dated batches first via FEFO rotation.",
                    generated_at=now_iso,
                )
            )

        # 3. Product Demand Trend & Pareto Rules
        perf = compute_product_performance(sales_df, medicines_df, categories_df, batch_inv_df)
        if len(perf) > 0:
            # Rule DEM-01: Growing demand >= +20%
            if perf["demand_growth_pct"].notna().any():
                surges = perf.loc[perf["demand_growth_pct"] >= 20.0].sort_values("demand_growth_pct", ascending=False)
                if len(surges) > 0:
                    top_s = surges.iloc[0]
                    recs.append(
                        Recommendation(
                            rule_id="DEM-01",
                            domain="Demand Trends",
                            title=f"{len(surges)} products experienced ≥20% demand growth (H2 vs H1)",
                            severity="Informational",
                            problem="Rising demand can trigger unexpected stockouts if static reorder points lag behind sales.",
                            supporting_data=f"Fastest mover: {top_s['medicine_name']} ({top_s['demand_growth_pct']:+.1f}% units; {int(top_s['h1_units'])} → {int(top_s['h2_units'])}).",
                            financial_impact_inr=None,
                            recommended_action="Re-run demand forecasting and raise safety stock/ROP for fast-growing SKUs.",
                            generated_at=now_iso,
                        )
                    )

                drops = perf.loc[perf["demand_growth_pct"] <= -20.0].sort_values("demand_growth_pct")
                if len(drops) > 0:
                    top_d = drops.iloc[0]
                    recs.append(
                        Recommendation(
                            rule_id="DEM-02",
                            domain="Demand Trends",
                            title=f"{len(drops)} products saw ≥20% demand decline (H2 vs H1)",
                            severity="Low",
                            problem="Ordering at historical levels for declining SKUs risks future overstock and expiry.",
                            supporting_data=f"Sharpest decline: {top_d['medicine_name']} ({top_d['demand_growth_pct']:+.1f}% units; {int(top_d['h1_units'])} → {int(top_d['h2_units'])}).",
                            financial_impact_inr=None,
                            recommended_action="Lower order quantities and inspect whether seasonality or stockouts explain the drop before discontinuing.",
                            generated_at=now_iso,
                        )
                    )

            # Rule PAR-01: Pareto revenue concentration
            n_80 = int(perf["in_pareto_80"].sum())
            share_skus = (n_80 / len(perf) * 100.0) if len(perf) > 0 else 0.0
            recs.append(
                Recommendation(
                    rule_id="PAR-01",
                    domain="Portfolio Strategy",
                    title=f"Top {n_80} products ({share_skus:.1f}% of catalog) generate ~80% of revenue",
                    severity="Medium" if share_skus <= 20.0 else "Informational",
                    problem="Revenue is concentrated in a focused subset of core medicines.",
                    supporting_data=f"{n_80} out of {len(perf)} medicines drive ~80% of {format_inr(float(perf['net_revenue_inr'].sum()), compact=True)} net revenue.",
                    financial_impact_inr=None,
                    recommended_action="Enforce near-100% shelf availability and dual-supplier backup on Class A / Pareto-80 medicines.",
                    generated_at=now_iso,
                )
            )

        # Rule DSC-01: Discount spend audit
        tot_disc = float(sales_df["discount"].sum())
        tot_gross = float(sales_df["gross_amount"].sum())
        if tot_disc > 0 and tot_gross > 0:
            disc_qty = float(sales_df.loc[sales_df["discount"] > 0, "quantity"].mean())
            full_qty = float(sales_df.loc[sales_df["discount"] == 0, "quantity"].mean()) if (sales_df["discount"] == 0).any() else 0.0
            recs.append(
                Recommendation(
                    rule_id="DSC-01",
                    domain="Pricing & Margin",
                    title=f"Discounts consumed {format_inr(tot_disc, compact=True)} ({tot_disc / tot_gross * 100:.2f}% of gross revenue)",
                    severity="Low" if (tot_disc / tot_gross) < 0.02 else "Medium",
                    problem="Unstructured discounting lowers gross profit margin unless it reliably lifts basket volume.",
                    supporting_data=f"Avg units/line — Discounted: {disc_qty:.2f} vs Full-price: {full_qty:.2f}.",
                    financial_impact_inr=round(tot_disc, 2),
                    recommended_action="Restrict discretionary discounts to near-expiry clearance or validated basket-building bundles.",
                    generated_at=now_iso,
                )
            )

    # 4. Supplier Concentration & Price Inflation Rules
    if len(purchases_df) > 0:
        _, sup_meta = compute_supplier_analytics(suppliers_df, purchases_df, sales_df, write_offs_df, batches_df)
        recs.append(
            Recommendation(
                rule_id="SUP-01",
                domain="Suppliers & Pricing",
                title=f"Supplier concentration HHI is {sup_meta['hhi']:,.0f} ({sup_meta['concentration_level']})",
                severity="High" if sup_meta["hhi"] >= 2500 else ("Medium" if sup_meta["hhi"] >= 1500 else "Informational"),
                problem="High reliance on a few suppliers elevates supply-disruption and price-negotiation risk.",
                supporting_data=f"Active suppliers: {sup_meta['total_suppliers']} | Top-5 spend share: {sup_meta['top5_share_pct']:.1f}%.",
                financial_impact_inr=None,
                recommended_action=(
                    "Qualify secondary approved suppliers for high-volume SKUs."
                    if sup_meta["hhi"] >= 1500
                    else "Current supplier base is well diversified; continue quarterly scorecard reviews."
                ),
                generated_at=now_iso,
            )
        )

    inf_df = compute_price_inflation_alerts(batches_df, medicines_df, min_batches=4)
    if len(inf_df) > 0:
        spiked = inf_df.loc[inf_df["price_change_pct"] >= 10.0]
        if len(spiked) > 0:
            worst = spiked.iloc[0]
            recs.append(
                Recommendation(
                    rule_id="PRC-01",
                    domain="Suppliers & Pricing",
                    title=f"Purchase costs rose ≥10% for {len(spiked)} products over time",
                    severity="High" if float(worst["price_change_pct"]) >= 20.0 else "Medium",
                    problem="Rising supplier unit costs compress gross margins if retail pricing remains unchanged.",
                    supporting_data=(
                        f"Largest increase: {worst['medicine_name']} ({worst['price_change_pct']:+.1f}%, "
                        f"₹{worst['early_avg_price']:.2f} → ₹{worst['recent_avg_price']:.2f})."
                    ),
                    financial_impact_inr=None,
                    recommended_action="Renegotiate rates with alternative approved suppliers or review MRP/margin targets for affected SKUs.",
                    generated_at=now_iso,
                )
            )

    recs.sort(key=lambda r: (SEVERITY_ORDER.get(r.severity, 99), -(r.financial_impact_inr or 0.0)))
    return recs
