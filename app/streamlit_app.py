"""Hospital Operations Command Centre (Team 8, Project 8).

Named user: the Bed Manager / Patient-Flow Coordinator of a regional hospital network.
Decision supported: each morning, which service lines face bed pressure in the next
two weeks, and which in-house patients should get discharge planning first.

EDUCATIONAL PROTOTYPE ON SYNTHETIC (SYNTHEA) DATA. Not a clinical tool.

Run:  streamlit run app/streamlit_app.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_access import MissingDataError, in_house, kpis, load, simulate_discharge_delay  # noqa: E402
from hospops import config  # noqa: E402
import flow  # noqa: E402
from backdrop import BACKDROP_CSS, backdrop_html  # noqa: E402
from theme import CSS, SERVICE_LINE_COLORS, kpi_grid, register_plotly_template, tag  # noqa: E402

st.set_page_config(page_title="Hospital Ops Command Centre", page_icon="🏥", layout="wide")
st.markdown(CSS + BACKDROP_CSS, unsafe_allow_html=True)
st.markdown(backdrop_html(), unsafe_allow_html=True)
register_plotly_template()
LINE_MAP = SERVICE_LINE_COLORS   # colour follows the service line, never its rank


def fmt(value, pattern):
    return "–" if value is None else pattern.format(value)


@st.cache_data(show_spinner="Loading curated data…")
def get_data():
    return load()


try:
    D = get_data()
except MissingDataError as e:
    st.error(str(e))
    st.stop()

stays_all, census_all, daily, preds, fc = D["stays"], D["census"], D["daily"], D["preds"], D["forecast"]
M, FM, man = D["metrics"], D["forecast_metrics"], D["manifest"]

# ------------------------------------------------------------------ sidebar filters
st.sidebar.markdown("### Filters")
lines_all = sorted(stays_all["service_line"].unique())
lines = st.sidebar.multiselect("Service line", lines_all, default=lines_all)
dmin, dmax = stays_all["admit_date"].min().date(), stays_all["admit_date"].max().date()
default_from = max(dmin, (pd.Timestamp(dmax) - pd.DateOffset(months=12)).date())
date_from, date_to = st.sidebar.date_input("Admission date range", (default_from, dmax), min_value=dmin, max_value=dmax)
hospitals = ["All hospitals"] + sorted(stays_all["hospital"].dropna().unique())
hosp = st.sidebar.selectbox("Hospital (drill-down)", hospitals)
st.sidebar.markdown("---")
st.sidebar.markdown("**What the labels mean**")
st.sidebar.markdown(f"{tag('OBSERVED')} from the records<br>{tag('ESTIMATE')} derived with a stated assumption<br>"
                    f"{tag('PREDICTION')} model output<br>{tag('SIMULATED')} synthetic or what-if",
                    unsafe_allow_html=True)
st.sidebar.caption("All patients are synthetic (Synthea). Identifiers are salted hashes.")

f = stays_all[stays_all["service_line"].isin(lines) &
              stays_all["admit_date"].between(pd.Timestamp(date_from), pd.Timestamp(date_to))]
if hosp != "All hospitals":
    f = f[f["hospital"] == hosp]
cen = census_all[census_all["service_line"].isin(lines) &
                 census_all["date"].between(pd.Timestamp(date_from), pd.Timestamp(date_to))]

# ------------------------------------------------------------------ status board header
dq = man.get("data_quality", {})
status_ok = man.get("status") == "ok"
q = sum(v.get("quarantined", 0) for v in dq.values()) if dq else 0
st.markdown(f"""
<div class="board">
  <div>
    <h1>Hospital Operations Command Centre</h1>
    <p>Anticipate bed pressure and decide who gets discharge planning first. For the Bed Manager and
    patient-flow team. Educational prototype on synthetic data, not a clinical decision tool.</p>
  </div>
  <div class="board-status">
    <span class="chip"><span class="dot {'' if status_ok else 'bad'}"></span>Pipeline {'OK' if status_ok else 'failed'}</span>
    <span class="chip teal">Data to <b>{man.get('data_end', dmax)}</b></span>
    <span class="chip"><b>{len(stays_all):,}</b> stays</span>
    <span class="chip coral"><b>{q}</b> rows quarantined</span>
    <span class="chip amber">Showing <b>{len(f):,}</b> stays</span>
  </div>
</div>""", unsafe_allow_html=True)

tabs = st.tabs(["Pipeline flow", "Overview", "Demand & occupancy", "Length of stay", "Discharge worklist",
                "Model performance", "Data quality & stream", "About & limits"])
pipe_tab, tabs = tabs[0], tabs[1:]

# ================================================================== 0 PIPELINE FLOW (animated replay)
with pipe_tab:
    n_high = int((preds["long_stay_band"] == "High").sum())
    stages = flow.build_stages(man, M, FM, D["stream_metrics"], n_high)
    components.html(flow.render(stages, man.get("run_id", "?"), status_ok), height=725, scrolling=False)
    st.markdown("<div class='note'>Each stage writes its own layer: raw CSV stays untouched, validated and curated "
                "tables are Parquet, and the app reads only the curated layer. Re-run any stage with "
                "<code>python -m hospops.pipeline --stage curate</code>.</div>", unsafe_allow_html=True)

# ================================================================== 1 OVERVIEW
with tabs[0]:
    k = kpis(f, cen)
    fut = fc[(fc["kind"] == "forecast") & (fc["series"] == "network_census")]
    wl = preds[preds["long_stay_band"] == "High"]
    st.markdown(kpi_grid([
        {"label": "Admissions (stays)", "value": fmt(k["admissions"], "{:,}"), "kind": "OBSERVED",
         "help": f"{k['admissions_per_day']} per day"},
        {"label": "Average length of stay", "value": fmt(k["alos_days"], "{} d"), "kind": "OBSERVED",
         "help": f"median {k['median_los_days']} d"},
        {"label": "Long-stay rate (7 d+)", "value": fmt(k["long_stay_rate"], "{:.1%}"), "kind": "OBSERVED"},
        {"label": "30-day return rate", "value": fmt(k["return_30d_rate"], "{:.1%}"), "kind": "OBSERVED",
         "help": f"unplanned only {k['unplanned_readmit_rate']:.1%}" if k["unplanned_readmit_rate"] is not None else None},
        {"label": "Admitted via ED", "value": fmt(k["via_ed_rate"], "{:.1%}"), "kind": "OBSERVED",
         "help": "ED visit in the 24 h before"},
        {"label": "Bed-days used", "value": fmt(k["bed_days"], "{:,}"), "kind": "OBSERVED", "help": "midnight census sum"},
        {"label": "Average occupancy", "value": fmt(k["avg_occupancy_est"], "{:.0%}"), "kind": "ESTIMATE",
         "help": "census ÷ simulated capacity"},
        {"label": f"Pressure line-days (≥{config.OCCUPANCY_ALERT:.0%})", "value": fmt(k["pressure_line_days"], "{:,}"),
         "kind": "ESTIMATE", "help": "service-line days at or over the alert"},
        {"label": "Peak census, next 14 days", "kind": "PREDICTION",
         "value": fmt(float(fut["model_forecast"].max()) if len(fut) else None, "{:.1f} beds"),
         "help": f"from {fut['date'].min().date()}" if len(fut) else None},
        {"label": "High long-stay-risk stays", "value": fmt(len(wl), "{:,}"), "kind": "PREDICTION",
         "help": "scored since Aug 2024"},
    ]), unsafe_allow_html=True)

    st.subheader("How patients move through the hospital")
    st.caption("Each band is a group of stays in the current filter (OBSERVED): how they arrived, which service line "
               "took them, how long they stayed, and what happened in the 30 days after discharge.")
    if len(f):
        j = f.copy()
        j["arrival"] = np.where(j["via_ed"] == 1, "Arrived via ED", "Direct or planned admission")
        j["outcome"] = np.select(
            [j["died_in_stay"] == 1, j["readmit_30d"] == 1, j["planned_readmit"] == 1, j["readmit_any_30d"] == 0],
            ["Died in hospital", "Unplanned return within 30 d", "Planned return within 30 d", "Home, no return in 30 d"],
            "Too recent to know")
        bands = [b[2] for b in config.LOS_BANDS]
        arrivals = ["Arrived via ED", "Direct or planned admission"]
        lines_present = [l for l in LINE_MAP if l in set(j["service_line"])]
        outcomes = ["Home, no return in 30 d", "Planned return within 30 d", "Unplanned return within 30 d",
                    "Died in hospital", "Too recent to know"]
        labels = arrivals + lines_present + bands + outcomes
        idx = {n: i for i, n in enumerate(labels)}
        node_col = (["#0d9488", "#4f46e5"] + [LINE_MAP[l] for l in lines_present] + ["#94a3b8", "#64748b", "#334155"]
                    + ["#16a34a", "#d97706", "#e11d48", "#475569", "#cbd5e1"])
        src, dst, val, col = [], [], [], []

        def hexa(h, a):
            h = h.lstrip("#")
            return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{a})"

        for a_col, b_col in [("arrival", "service_line"), ("service_line", "los_band"), ("los_band", "outcome")]:
            for (a, b), n in j.groupby([a_col, b_col]).size().items():
                src.append(idx[a]); dst.append(idx[b]); val.append(int(n)); col.append(hexa(node_col[idx[a]], .35))
        sk = go.Figure(go.Sankey(
            arrangement="snap",
            node=dict(label=[f"{l}" for l in labels], color=node_col, pad=14, thickness=14,
                      line=dict(color="#ffffff", width=1),
                      hovertemplate="%{label}: %{value} stays<extra></extra>"),
            link=dict(source=src, target=dst, value=val, color=col,
                      hovertemplate="%{source.label} → %{target.label}: %{value} stays<extra></extra>")))
        sk.update_layout(height=430, margin=dict(l=10, r=10, t=10, b=10), font=dict(size=12))
        st.plotly_chart(sk, key="ov_sankey")

    st.subheader("Monthly admissions and average LOS")
    mon = (f.assign(month=f["admit_date"].dt.to_period("M").dt.to_timestamp())
             .groupby(["month", "service_line"]).agg(admissions=("encounter_id", "count"),
                                                     alos=("los_days", "mean")).reset_index())
    a, b = st.columns(2)
    a.plotly_chart(px.bar(mon, x="month", y="admissions", color="service_line", color_discrete_map=LINE_MAP,
                          labels={"admissions": "Admissions (OBSERVED)"}), key="ov1")
    alos = f.assign(month=f["admit_date"].dt.to_period("M").dt.to_timestamp()).groupby("month")["los_days"].mean()
    b.plotly_chart(px.line(alos.reset_index(), x="month", y="los_days", markers=True,
                           labels={"los_days": "Average LOS, days (OBSERVED)"}), key="ov2")
    st.markdown("<div class='note'><b>Morning routine.</b> Check Demand &amp; occupancy for lines forecast above the "
                "alert line, then open the Discharge worklist and work down it within today's capacity.</div>",
                unsafe_allow_html=True)

# ================================================================== 2 DEMAND
with tabs[1]:
    st.subheader("Q1 · Which days and service lines face demand pressure?")
    by_line = cen.groupby(["date", "service_line"])[["census", "assumed_beds_SIMULATED"]].sum().reset_index()
    by_line["occupancy_est"] = by_line["census"] / by_line["assumed_beds_SIMULATED"]
    pressure = (by_line.assign(pressure=by_line["occupancy_est"] >= config.OCCUPANCY_ALERT)
                .groupby("service_line").agg(days=("date", "nunique"), pressure_days=("pressure", "sum"),
                                             avg_occ=("occupancy_est", "mean"), peak_census=("census", "max"),
                                             beds=("assumed_beds_SIMULATED", "max")).reset_index())
    pressure["pressure_share"] = pressure["pressure_days"] / pressure["days"]
    a, b = st.columns([3, 2])
    net = cen.groupby("date")[["census", "assumed_beds_SIMULATED", "admissions", "discharges"]].sum().reset_index()
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=net["date"], y=net["census"].rolling(7, min_periods=1).mean(), name="Census, 7-day mean (OBSERVED)"))
    fig.add_trace(go.Scatter(x=net["date"], y=net["assumed_beds_SIMULATED"] * config.OCCUPANCY_ALERT, name="Alert line (SIMULATED capacity)",
                             line=dict(dash="dash", color="#cf222e")))
    fig.update_layout(height=360, yaxis_title="Occupied beds at midnight", legend=dict(orientation="h"))
    a.plotly_chart(fig, key="d1")
    b.dataframe(pressure.sort_values("pressure_share", ascending=False)
                .style.format({"avg_occ": "{:.0%}", "pressure_share": "{:.1%}"}), hide_index=True)
    b.caption("Pressure day = occupancy estimate ≥ alert threshold. Capacity is SIMULATED (p95 census ÷ 0.9).")

    dow = f.assign(dow=f["admit_date"].dt.day_name(), month=f["admit_date"].dt.month_name().str[:3])
    order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    heat = dow.pivot_table(index="dow", columns="month", values="encounter_id", aggfunc="count").reindex(order)
    heat = heat[[m for m in ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"] if m in heat]]
    st.plotly_chart(px.imshow(heat, color_continuous_scale="Blues", aspect="auto",
                              labels=dict(color="Admissions"), title="Admissions by weekday × month (OBSERVED)"), key="d2")

    st.subheader("Bed census replay, week by week")
    st.caption("Press play to watch the average midnight census of each service line move through the selected period "
               "(OBSERVED). Grey marks show each line's simulated capacity.")
    wk = (cen.assign(week=cen["date"].dt.to_period("W").dt.start_time)
             .groupby(["week", "service_line"], as_index=False)
             .agg(census=("census", "mean"), beds=("assumed_beds_SIMULATED", "max")))
    weeks = sorted(wk["week"].unique())[-26:]
    wk = wk[wk["week"].isin(weeks)].sort_values(["week", "service_line"])
    if len(wk):
        wk["week_label"] = wk["week"].dt.strftime("%d %b %Y")
        order = [l for l in LINE_MAP if l in set(wk["service_line"])]
        anim = px.bar(wk, x="service_line", y="census", color="service_line", animation_frame="week_label",
                      color_discrete_map=LINE_MAP, category_orders={"service_line": order},
                      range_y=[0, max(1.0, float(wk[["census", "beds"]].max().max()) * 1.1)],
                      labels={"census": "Average occupied beds at midnight", "service_line": "", "week_label": "Week of"})
        caps = wk.groupby("service_line")["beds"].max().reindex(order)
        anim.add_trace(go.Scatter(x=order, y=caps.values, mode="markers", name="Simulated capacity",
                                  marker=dict(symbol="line-ew", size=38, line=dict(width=2, color="#5b6b7a")),
                                  hovertemplate="%{x}: %{y} beds (SIMULATED)<extra></extra>"))
        anim.update_layout(showlegend=False, height=420)
        anim.layout.updatemenus[0].buttons[0].args[1]["frame"]["duration"] = 450
        anim.layout.updatemenus[0].buttons[0].args[1]["transition"]["duration"] = 300
        st.plotly_chart(anim, key="d_anim")

    st.subheader("14-day bed-demand forecast")
    series = st.selectbox("Series", ["network_census"] + [s for s in fc["series"].unique() if s.startswith("census::")])
    s = fc[fc["series"] == series].sort_values("date")
    show = s[s["date"] >= s["date"].max() - pd.Timedelta(days=120)]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=show["date"], y=show["actual"], name="Actual census (OBSERVED)", mode="lines"))
    fig.add_trace(go.Scatter(x=show["date"], y=show["baseline_forecast"], name="Seasonal-naive baseline", line=dict(dash="dot")))
    fig.add_trace(go.Scatter(x=show["date"], y=show["model_forecast"], name="GBM forecast (PREDICTION)", line=dict(width=3)))
    fig.add_vrect(x0=s[s["kind"] == "forecast"]["date"].min(), x1=s["date"].max(), fillcolor="#8250df", opacity=0.08,
                  annotation_text="next 14 days")
    fig.update_layout(height=380, legend=dict(orientation="h"))
    st.plotly_chart(fig, key="d3")
    m = FM.get(series, {})
    if m:
        st.caption(f"Back-test {m['test_from']} → {m['test_to']}: model MAE **{m['model_mae']}** vs baseline "
                   f"**{m['baseline_mae']}** beds (mean census {m['mean_actual']}). Each point is a true 14-day-ahead forecast.")

    st.subheader("What-if · discharge delays (SIMULATED)")
    st.caption("Stretch goal: what happens to bed demand if some discharges slip (e.g. awaiting social care or transport)?")
    w1, w2, w3 = st.columns(3)
    share = w1.slider("Share of discharges delayed", 0.0, 0.5, 0.15, 0.05)
    delay = w2.slider("Delay (days)", 1, 5, 2)
    cap_pct = w3.slider("Capacity change (%)", -30, 30, 0, 5)
    window = f[f["admit_date"] >= f["admit_date"].max() - pd.Timedelta(days=180)]
    sim = simulate_discharge_delay(window, share, delay)
    cap = net["assumed_beds_SIMULATED"].iloc[-1] * (1 + cap_pct / 100) if len(net) else 1
    sim = sim[sim["date"] >= window["admit_date"].min() + pd.Timedelta(days=30)]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=sim["date"], y=sim["baseline_census"], name="Observed census"))
    fig.add_trace(go.Scatter(x=sim["date"], y=sim["simulated_census"], name="With delays (SIMULATED)"))
    fig.add_hline(y=cap * config.OCCUPANCY_ALERT, line_dash="dash", line_color="#cf222e", annotation_text="alert")
    fig.update_layout(height=320, legend=dict(orientation="h"))
    st.plotly_chart(fig, key="d4")
    extra = (sim["simulated_census"] - sim["baseline_census"]).sum()
    over_b = int((sim["baseline_census"] >= cap * config.OCCUPANCY_ALERT).sum())
    over_s = int((sim["simulated_census"] >= cap * config.OCCUPANCY_ALERT).sum())
    st.markdown(f"{tag('SIMULATED')} **+{extra:,.0f} bed-days**; pressure days {over_b} → **{over_s}** "
                f"(selected lines, last ~150 days). Scenario arithmetic, not a causal estimate.", unsafe_allow_html=True)

# ================================================================== 3 LOS
with tabs[2]:
    st.subheader("Q2 · Which operational patterns are associated with longer stays?")
    st.caption("Associations in synthetic data, not causes. Use them to decide where to look, not what to change.")
    a, b = st.columns(2)
    a.plotly_chart(px.box(f, x="service_line", y="los_days", points=False, log_y=True, color="service_line",
                          color_discrete_map=LINE_MAP, labels={"los_days": "LOS days (log)"},
                          title="LOS distribution by service line (OBSERVED)").update_layout(showlegend=False), key="l1")
    g = f.assign(weekend=f["admit_date"].dt.dayofweek >= 5, cond_bin=pd.cut(f["active_conditions"], [-1, 2, 5, 9, 100],
                                                                             labels=["0-2", "3-5", "6-9", "10+"]))
    dim = b.selectbox("Pattern", ["age_group", "via_ed", "payer_group", "weekend", "cond_bin", "icu_in_spell", "gender"],
                      format_func=lambda x: {"cond_bin": "active chronic conditions", "via_ed": "admitted via ED",
                                             "icu_in_spell": "ICU during spell (known only after)"}.get(x, x))
    t = g.groupby(dim, observed=True).agg(n=("encounter_id", "count"), long_stay_rate=("los_days", lambda x: (x >= 7).mean()),
                                          median_los=("los_days", "median")).reset_index()
    t[dim] = t[dim].astype(str)
    b.plotly_chart(px.bar(t, x=dim, y="long_stay_rate", text="n", title="Long-stay rate (≥7 d) by pattern (OBSERVED)")
                   .update_yaxes(tickformat=".0%"), key="l2")
    st.markdown("**Drill-down:** admission reasons inside a service line")
    sl = st.selectbox("Service line", lines_all, index=lines_all.index("Oncology") if "Oncology" in lines_all else 0)
    rt = (f[f["service_line"] == sl].groupby("reason_desc")
          .agg(spells=("encounter_id", "count"), median_los=("los_days", "median"),
               long_stay_rate=("los_days", lambda x: (x >= 7).mean()), return_30d=("readmit_any_30d", "mean"))
          .sort_values("spells", ascending=False).reset_index())
    st.dataframe(rt.style.format({"median_los": "{:.1f}", "long_stay_rate": "{:.0%}", "return_30d": "{:.0%}"}),
                 hide_index=True)

# ================================================================== 4 WORKLIST
with tabs[3]:
    st.subheader("Discharge-planning worklist")
    st.warning("Operational prioritisation only. A risk score is a prompt for the discharge team to review a case — "
               "it is not a clinical judgement, diagnosis or treatment recommendation.")
    pmin, pmax = preds["admit_date"].min().date(), (preds["discharge_date"].max() - pd.Timedelta(days=1)).date()
    c1, c2, c3 = st.columns(3)
    as_of = pd.Timestamp(c1.date_input("As-of date (replayed day)", pmax - pd.Timedelta(days=7) if pmax else pmin,
                                       min_value=pmin, max_value=pmax))
    capacity = c2.number_input("Team capacity (reviews today)", 1, 50, config.WORKLIST_CAPACITY)
    sort_by = c3.selectbox("Rank by", ["long_stay_risk", "return_30d_risk"],
                           format_func=lambda x: {"long_stay_risk": "Long-stay risk (primary)",
                                                  "return_30d_risk": "30-day return risk (secondary)"}[x])
    house = in_house(preds[preds["service_line"].isin(lines)], as_of)
    if hosp != "All hospitals":
        house = house[house["hospital"] == hosp]
    house = house.sort_values(sort_by, ascending=False)
    st.markdown(f"{tag('OBSERVED')} **{len(house)}** patients in a bed at midnight on {as_of.date()} · "
                f"{tag('PREDICTION')} **{int((house['long_stay_band'] == 'High').sum())}** high long-stay risk",
                unsafe_allow_html=True)
    review_path = config.DATA / "review_status.csv"
    saved = pd.read_csv(review_path) if review_path.exists() else pd.DataFrame(columns=["encounter_id", "review_status", "note"])
    top = house.head(int(capacity)).merge(saved, on="encounter_id", how="left")
    top["review_status"] = top["review_status"].fillna("Not reviewed")
    top["note"] = top["note"].fillna("")
    view = top[["encounter_id", "patient_id", "service_line", "hospital", "day_of_stay", "age_group", "long_stay_band",
                "long_stay_risk", "pred_los_days", "pred_los_band", "return_30d_risk", "reason_codes", "review_status", "note"]]
    edited = st.data_editor(
        view, hide_index=True, key="wl",
        column_config={
            "encounter_id": st.column_config.TextColumn("Spell (hash)", disabled=True),
            "patient_id": st.column_config.TextColumn("Patient (hash)", disabled=True),
            "long_stay_risk": st.column_config.ProgressColumn("Long-stay risk", min_value=0, max_value=1, format="%.2f"),
            "return_30d_risk": st.column_config.ProgressColumn("30-d return risk", min_value=0, max_value=1, format="%.2f"),
            "pred_los_days": st.column_config.NumberColumn("Pred. LOS (d)", format="%.1f"),
            "reason_codes": st.column_config.TextColumn("Why flagged (top drivers)", width="large"),
            "review_status": st.column_config.SelectboxColumn("Review status", options=[
                "Not reviewed", "Plan started", "No action needed", "Escalated"]),
        },
        disabled=[c for c in view.columns if c not in ("review_status", "note")])
    if st.button("💾 Save review status"):
        keep = saved[~saved["encounter_id"].isin(edited["encounter_id"])]
        pd.concat([keep, edited[["encounter_id", "review_status", "note"]]]).to_csv(review_path, index=False)
        st.success(f"Saved {len(edited)} rows to {review_path.name} (local file, synthetic IDs only).")
    with st.expander("How to read this list"):
        st.markdown(f"""
* **Long-stay risk** = probability the spell lasts ≥7 days, from features known **at admission** (Spark MLlib logistic
  regression). High band = above the threshold that flags ~20% of stays on validation data.
* **Why flagged** = the three largest positive contributions (coefficient × standardised value) for this patient.
* **Pred. LOS** = gradient-boosting estimate in days; test MAE ≈ {M.get('los', {}).get('test', {}).get('model_mae_days', '?')} days.
* Outcomes for the replayed day (actual LOS) are hidden here on purpose; see *Model performance* for evaluation.
""")

# ================================================================== 5 MODEL PERFORMANCE
with tabs[4]:
    st.subheader("Q3 · How well do the models identify the target group, and where do they fail?")
    task = st.radio("Model", ["long_stay", "return_30d"], horizontal=True,
                    format_func=lambda x: {"long_stay": "Long stay ≥7 d (primary)", "return_30d": "30-day return (secondary)"}[x])
    R = M.get(task, {})
    if R:
        rows = []
        for name in ["baseline_service_line_rate", "spark_logistic_regression", "gradient_boosting"]:
            for part in ["valid", "test"]:
                r = R[name][part]
                rows.append({"model": name, "split": part, "n": r["n"], "prevalence": r["prevalence"], "ROC-AUC": r["roc_auc"],
                             "PR-AUC": r["pr_auc"], "precision": r["precision"], "recall": r["recall"],
                             "FPR": r["false_positive_rate"], "Brier": r["brier"]})
        st.dataframe(pd.DataFrame(rows), hide_index=True)
        st.caption(f"Chosen: **{R['chosen_model']}** — {R['selection_rule']}. Threshold fixed on validation (flag ~20%), "
                   f"test reported once. Train/valid/test split by discharge date with 30-day gaps.")
        a, b = st.columns(2)
        tc = pd.DataFrame(R["threshold_curve_test"])
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=tc["flag_share"], y=tc["recall"], name="Recall (capture)", mode="lines+markers"))
        fig.add_trace(go.Scatter(x=tc["flag_share"], y=tc["precision"], name="Precision", mode="lines+markers"))
        fig.update_layout(title="Alert volume vs capture (test)", xaxis_title="Share of stays flagged", height=340,
                          xaxis_tickformat=".0%", yaxis_tickformat=".0%", legend=dict(orientation="h"))
        a.plotly_chart(fig, key="m1")
        cal = pd.DataFrame(R["calibration_test"])
        fig = px.scatter(cal, x="mean_pred", y="observed", size="n", title="Calibration (test, deciles)")
        fig.add_shape(type="line", x0=0, y0=0, x1=cal["mean_pred"].max(), y1=cal["mean_pred"].max(), line=dict(dash="dash"))
        fig.update_layout(height=340)
        b.plotly_chart(fig, key="m2")
        st.markdown("**Subgroup performance (test)** — race/ethnicity and gender are *not* model inputs; they are audited here.")
        sg = pd.DataFrame(R["subgroups_test"])
        st.dataframe(sg, hide_index=True)
        a, b = st.columns(2)
        a.markdown("**Errors by service line (test)**")
        a.dataframe(pd.DataFrame(R["error_by_service_line_test"]), hide_index=True)
        b.markdown("**Top model drivers (LR coefficients, standardised)**")
        co = pd.DataFrame(R["lr_coefficients"]).head(12)
        b.plotly_chart(px.bar(co, x="coef", y="feature", orientation="h").update_layout(height=380, yaxis=dict(autorange="reversed")),
                       key="m3")
        st.json(R["error_profile"], expanded=False)
    L = M.get("los", {})
    if L:
        st.subheader("Length-of-stay band and days")
        t = L["test"]
        c = st.columns(4)
        c[0].metric("Macro-F1 model (test)", t["model_macro_f1"], f"{t['model_macro_f1'] - t['baseline_macro_f1']:+.3f} vs baseline")
        c[1].metric("Macro-F1 baseline", t["baseline_macro_f1"])
        c[2].metric("LOS MAE model (days)", t["model_mae_days"], f"{t['model_mae_days'] - t['baseline_mae_days']:+.2f} vs baseline",
                    delta_color="inverse")
        c[3].metric("LOS MAE baseline", t["baseline_mae_days"])
        cm = pd.DataFrame(t["confusion_model"], index=L["labels"], columns=L["labels"])
        st.plotly_chart(px.imshow(cm, text_auto=True, color_continuous_scale="Purples",
                                  labels=dict(x="Predicted", y="Actual"), title="LOS band confusion matrix (test)"), key="m4")
    U = M.get("unplanned_readmission_check")
    if U:
        st.info(f"**Unplanned 30-day readmission was not modelled.** Only {U['positives']} positives out of {U['labelled']} "
                f"labelled spells ({U['rate']:.1%}), {U['positives_in_test']} in the test period — too few for a valid "
                "evaluation. Most returns in Synthea are scheduled treatment cycles (oncology, transplant).")

# ================================================================== 6 DATA QUALITY + STREAM
with tabs[5]:
    st.subheader("Data quality (latest pipeline run)")
    if dq:
        rows = [{"table": t, "valid_rows": v.get("valid_rows"), "quarantined": v.get("quarantined"),
                 "reasons": ", ".join(f"{k}: {n}" for k, n in v.get("by_reason", {}).items()) or "—"} for t, v in dq.items()]
        st.dataframe(pd.DataFrame(rows), hide_index=True)
        st.caption("Encounter faults come from `encounters_zz_INJECTED_FAULTS.csv` — 60 SIMULATED broken rows added to "
                   "prove the checks work. Expected counts are in data/raw/INJECTED_FAULTS_expected.json.")
    cur = man.get("curated", {})
    if cur:
        c = st.columns(4)
        c[0].metric("Inpatient encounters", f"{cur.get('raw_inpatient_encounters', 0):,}")
        c[1].metric("Hospital spells (after stitching)", f"{cur.get('stays', 0):,}")
        c[2].metric("Multi-segment spells", f"{cur.get('multi_segment_spells', 0):,}", help="transfers merged into one stay")
        c[3].metric("Planned-readmission share", f"{cur.get('planned_readmit_rate', 0):.1%}")
    st.markdown("**Pipeline stages**")
    st.dataframe(pd.DataFrame(man.get("stages", {})).T, )
    with st.expander("Raw file manifest (row counts + SHA-256 prove raw data is preserved)"):
        st.dataframe(pd.DataFrame(man.get("raw", {})).T)
    st.subheader("Simulated stream replay")
    S = D["stream"]
    sm = D["stream_metrics"]
    if S is not None and len(S):
        st.markdown(f"{tag('SIMULATED')} {sm.get('label', '')}: {sm.get('events')} admission events replayed in "
                    f"{sm.get('batches')} micro-batches; local latency median {sm.get('latency_median_s')} s, "
                    f"p95 {sm.get('latency_p95_s')} s.", unsafe_allow_html=True)
        last = S.sort_values("batch_id").groupby(["window_start", "service_line"]).tail(1)
        st.plotly_chart(px.bar(last, x="window_start", y="admissions", color="service_line", color_discrete_map=LINE_MAP,
                               title="Daily admissions computed by the streaming query (SIMULATED replay)"), key="s1")
    else:
        st.caption("Run `python -m hospops.streaming` to populate this panel.")

# ================================================================== 7 ABOUT
with tabs[6]:
    st.markdown(Path(__file__).with_name("about.md").read_text())
