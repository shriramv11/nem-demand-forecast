"""Public dashboard: day-ahead Victorian electricity demand forecasts vs AEMO.

Reads ONLY from the cloud database, as a read-only role.
Run locally:  streamlit run dashboard/streamlit_app.py
"""
import altair as alt
import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text

st.set_page_config(page_title="VIC Electricity Demand Forecast", page_icon="⚡", layout="wide")

REPO = "https://github.com/Shriram11v/nem-demand-forecast"
HOLDOUT = ("2026-06-01", "2026-11-30")
SERIES = ["This model", "AEMO forecast", "Actual"]
COLORS = ["#257de0", "#f47230", "#3d3d3d"]          # model, AEMO, actual
DASHES = [[1, 0], [6, 3], [1, 0]]                   # AEMO dashed: identity isn't carried by colour alone
MODEL_NAMES = {
    "final_correction": "Correction model (this project)",
    "aemo_predispatch": "AEMO pre-dispatch",
    "final_independent": "Independent model (open data only)",
    "naive_7d": "Seasonal naive (same time last week)",
}


# ---------- data ----------
@st.cache_resource
def engine():
    return create_engine(st.secrets["DATABASE_URL"], pool_pre_ping=True)


@st.cache_data(ttl=1800)
def query(sql: str, **params) -> pd.DataFrame:
    with engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params)


def load_forecasts() -> pd.DataFrame:
    return query("""
        SELECT f.target_date, f.interval_end, f.issued_at, f.model_version,
               f.forecast_mw::float AS model, a.forecast_mw::float AS aemo, d.demand_mw::float AS actual
        FROM results.forecasts f
        LEFT JOIN clean.aemo_forecast_d1 a USING (interval_end)
        LEFT JOIN clean.demand_30min     d USING (interval_end)
        WHERE f.model = 'correction'
          AND f.target_date >= (SELECT max(target_date) FROM results.forecasts WHERE model = 'correction') - 13
        ORDER BY f.interval_end
    """)


def load_accuracy() -> pd.DataFrame:
    return query("""
        SELECT target_date, n_actual, model_mae::float, aemo_mae::float, model_bias::float,
               forecast_peak::float, actual_peak::float
        FROM results.v_live_accuracy WHERE model = 'correction'
        ORDER BY target_date DESC
    """)


def load_holdout() -> pd.DataFrame:
    return query("""
        SELECT b.model,
               count(DISTINCT b.target_date)                                        AS days,
               round(avg(abs(b.forecast_mw - d.demand_mw)), 1)::float               AS mae_mw,
               round(avg(abs(b.forecast_mw - d.demand_mw) / d.demand_mw) * 100, 2)::float AS mape_pct,
               round(avg(b.forecast_mw - d.demand_mw), 1)::float                    AS bias_mw
        FROM results.backtest_forecasts b
        JOIN clean.demand_30min d USING (interval_end)
        WHERE b.target_date BETWEEN :s AND :e
          AND b.model IN ('final_correction', 'aemo_predispatch', 'final_independent', 'naive_7d')
        GROUP BY b.model
        ORDER BY mae_mw
    """, s=HOLDOUT[0], e=HOLDOUT[1])


# ---------- chart ----------
def demand_chart(df: pd.DataFrame, height: int = 320, time_format: str = "%H:%M"):
    cols = {"model": "This model", "aemo": "AEMO forecast", "actual": "Actual"}
    present = [c for c in cols if df[c].notna().any()]
    long = (df.melt(id_vars="interval_end", value_vars=present, var_name="series", value_name="mw")
              .dropna(subset=["mw"]))
    long["series"] = long["series"].map(cols)
    long["start"] = long["interval_end"] - pd.Timedelta(minutes=30)

    hover = alt.selection_point(fields=["start"], nearest=True, on="pointerover", empty=False)
    base = alt.Chart(long).encode(
        x=alt.X("start:T", title=None, axis=alt.Axis(format=time_format)),
        y=alt.Y("mw:Q", title="Demand (MW)", scale=alt.Scale(zero=False)),
        color=alt.Color("series:N", scale=alt.Scale(domain=SERIES, range=COLORS),
                        legend=alt.Legend(orient="top", title=None)),
        strokeDash=alt.StrokeDash("series:N", scale=alt.Scale(domain=SERIES, range=DASHES), legend=None),
    )
    lines = base.mark_line(strokeWidth=2)
    points = base.mark_point(size=70, filled=True).encode(
        opacity=alt.condition(hover, alt.value(1), alt.value(0)),
        tooltip=[alt.Tooltip("start:T", title="Interval start", format="%a %d %b %H:%M"),
                 alt.Tooltip("series:N", title="Series"),
                 alt.Tooltip("mw:Q", title="MW", format=",.0f")],
    ).add_params(hover)
    rule = (alt.Chart(long).mark_rule(color="#999999", strokeWidth=1)
              .encode(x="start:T").transform_filter(hover))
    return (lines + points + rule).properties(height=height)


# ---------- page ----------
st.title("⚡ Victoria electricity demand: day-ahead forecast")
st.caption("A forecast of all 48 half-hours of tomorrow's Victorian demand, issued every day at 13:00 AEST "
           "and benchmarked against AEMO's own forecast. Fully automated: live data ingestion, "
           f"daily retraining and accuracy monitoring. [Code and methodology →]({REPO})")

fc = load_forecasts()
if fc.empty:
    st.info("No forecasts yet - the first scheduled run hasn't happened.")
    st.stop()

acc = load_accuracy()
hold = load_holdout()
latest = fc["target_date"].max()
day = fc[fc["target_date"] == latest]
peak = day.loc[day["model"].idxmax()]

# KPI row
k1, k2, k3, k4 = st.columns(4)
k1.metric(f"Forecast peak · {pd.Timestamp(latest):%a %d %b}", f"{peak['model']:,.0f} MW",
          help="Highest half-hour forecast for the target day")
k2.metric("Peak half-hour starts", f"{peak['interval_end'] - pd.Timedelta(minutes=30):%H:%M} AEST")

complete = acc[acc["n_actual"] == 48].head(7)
if len(complete):
    m, a = complete["model_mae"].mean(), complete["aemo_mae"].mean()
    k3.metric(f"Live MAE · last {len(complete)} complete day(s)", f"{m:,.0f} MW",
              delta=f"{m - a:+,.0f} MW vs AEMO", delta_color="inverse")
else:
    k3.metric("Live MAE", "—", help="Appears once the first forecast day is complete")

if {"final_correction", "aemo_predispatch"} <= set(hold["model"]):
    h = hold.set_index("model")["mae_mw"]
    k4.metric("Holdout MAE (Jun-Nov 2026)", f"{h['final_correction']:.1f} MW",
              delta=f"{(h['final_correction'] / h['aemo_predispatch'] - 1) * 100:+.1f}% vs AEMO",
              delta_color="inverse")

# Tomorrow
st.subheader(f"Forecast for {pd.Timestamp(latest):%A %d %B %Y}")
st.caption(f"Issued {pd.Timestamp(day['issued_at'].iloc[0]):%d %b %H:%M} AEST · model `{day['model_version'].iloc[0]}`")
st.altair_chart(demand_chart(day), theme="streamlit")

# Last 14 days
st.subheader("Last 14 days: forecast vs actual")
st.altair_chart(demand_chart(fc, height=280, time_format="%d %b"), theme="streamlit")

# Live accuracy table
st.subheader("Live accuracy by day")
table = acc.rename(columns={
    "target_date": "Day", "n_actual": "Half-hours observed", "model_mae": "Model MAE (MW)",
    "aemo_mae": "AEMO MAE (MW)", "model_bias": "Model bias (MW)",
    "forecast_peak": "Forecast peak (MW)", "actual_peak": "Actual peak (MW)"})
st.dataframe(table, hide_index=True)
st.caption("A day is scored once all 48 actual half-hours are in. Bias: positive = over-forecast.")

# Backtest
st.subheader("Out-of-sample holdout: June - November 2026")
st.dataframe(hold.assign(model=hold["model"].map(MODEL_NAMES)).rename(columns={
    "model": "Model", "days": "Days", "mae_mw": "MAE (MW)", "mape_pct": "MAPE (%)", "bias_mw": "Bias (MW)"}),
    hide_index=True)
st.caption("183 unseen days, evaluated once after pre-registering expectations. Correction model vs AEMO: "
           "-16.8 MW/day (95% block-bootstrap CI -26.7 to -6.9). Winter improvement confirmed on an unseen winter.")

with st.expander("How it works, and its limitations"):
    st.markdown(f"""
**Setup.** Forecasts are issued at 13:00 AEST on D-1 for the 48 half-hours of day D - just after AEMO
publishes its first full next-day forecast (~12:32). Every input is reconstructed *as it existed at 13:00*:
24h-ahead weather forecasts up to 13:00 on D, 48h-ahead after; demand lags of at least 2 days plus that morning.

**Models.** LightGBM with calendar, weather (Open-Meteo) and demand-history features. The *correction model*
learns AEMO's forecast error and adds it back; the *independent model* uses open data only.

**Evaluation.** Rolling monthly backtest with leakage tests; model selection on Feb 2024 - May 2026;
a 6-month holdout evaluated once.

**Limitations.**
- The holdout has no summer; on days above 25°C the correction model ties AEMO at best.
- The gain depends on AEMO's persistent under-forecast (worst in Oct-Nov); if AEMO corrects it, the gain shrinks.
- On unusual days the correction can amplify AEMO's error.

Data: AEMO NEMweb, Open-Meteo, Victorian Government calendars. Not affiliated with AEMO. [Source code]({REPO})
""")