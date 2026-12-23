"""
Spain Top 50 - Content Maturity, Release Lifecycle & Playlist Rotation dashboard.

Run:  streamlit run app.py
The raw file is read from Atlantic_Spain.csv next to this script (or data/Atlantic_Spain.csv).
"""
import os

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from lifecycle import (STAGE_COLORS, STAGES, add_stages, build_songs, churn_table,
                       compute_kpis, load_clean, monthly_rotation)

st.set_page_config(page_title="Spain Top 50 Lifecycle Analytics", page_icon="🎧", layout="wide")
_HERE = os.path.dirname(os.path.abspath(__file__))
_CANDIDATES = [os.environ.get("DATA_PATH", ""),
               os.path.join(_HERE, "Atlantic_Spain.csv"),
               os.path.join(_HERE, "data", "Atlantic_Spain.csv")]
DATA_PATH = next((p for p in _CANDIDATES if p and os.path.exists(p)), os.path.join(_HERE, "Atlantic_Spain.csv"))


# ------------------------------------------------------------------ data layer
@st.cache_data(show_spinner="Cleaning data and labelling lifecycle stages...")
def load_all(path_or_bytes):
    daily, report = load_clean(path_or_bytes)
    return add_stages(daily), report


@st.cache_data(show_spinner="Rebuilding lifecycles for this selection...")
def make_views(path_or_bytes, start, end, explicit, album_types):
    daily, _ = load_all(path_or_bytes)
    d = daily[(daily["date"] >= pd.Timestamp(start)) & (daily["date"] <= pd.Timestamp(end))]
    if explicit == "Explicit only":
        d = d[d["is_explicit"]]
    elif explicit == "Clean only":
        d = d[~d["is_explicit"]]
    d = d[d["album_type"].isin(album_types)]
    if d.empty:
        return d, pd.DataFrame(), pd.DataFrame()
    songs = build_songs(d)
    churn = churn_table(d) if d["date"].nunique() > 1 else pd.DataFrame()
    return d, songs, churn


# --------------------------------------------------------------------- sidebar
st.sidebar.title("🎧 Filters")
source = DATA_PATH
if not os.path.exists(DATA_PATH):
    st.error(f"Data file not found at `{DATA_PATH}`. Place Atlantic_Spain.csv in the same folder as app.py.")
    st.stop()

daily_all, quality = load_all(source)
dmin, dmax = daily_all["date"].min().date(), daily_all["date"].max().date()
rng = st.sidebar.date_input("Date range", (dmin, dmax), min_value=dmin, max_value=dmax)
if isinstance(rng, (tuple, list)) and len(rng) == 2:
    start, end = rng
else:
    start, end = dmin, dmax
explicit = st.sidebar.radio("Explicit content", ["All", "Explicit only", "Clean only"])
album_sel = st.sidebar.multiselect("Album type", ["single", "album"], default=["single", "album"])
stage_sel = st.sidebar.multiselect("Lifecycle stage", STAGES, default=STAGES,
                                   help="Filters song-days in the stage charts, and songs by their dominant stage.")
completed_only = st.sidebar.checkbox("Completed lifecycles only", value=True,
                                     help="Excludes songs already charting on the first day or still "
                                          "charting on the last day of the selected range (their lifetime is cut off).")
st.sidebar.caption("Churn and rotation use all songs matching the date/explicit/album filters. "
                   "Stage labels are computed once on the full history.")

if not album_sel or not stage_sel:
    st.warning("Select at least one album type and one lifecycle stage.")
    st.stop()

daily, songs, churn = make_views(source, start, end, explicit, tuple(album_sel))
if daily.empty or songs.empty:
    st.warning("No data for this selection.")
    st.stop()

songs = songs[songs["dominant_stage"].isin(stage_sel)]
daily_stage = daily[daily["stage"].isin(stage_sel)]
base = songs[songs["completed"]] if completed_only and songs["completed"].any() else songs
monthly = monthly_rotation(churn) if len(churn) else pd.DataFrame()
k = compute_kpis(songs, churn, completed_only)

st.title("Spain Top 50 — Content Maturity, Release Lifecycle & Playlist Rotation")
st.caption(f"{start:%d %b %Y} → {end:%d %b %Y} · {daily['date'].nunique()} daily snapshots · "
           f"{songs.shape[0]} songs in selection ({int(base.shape[0])} used for KPIs)")

tabs = st.tabs(["Overview", "Lifecycle timeline", "Entry vs exit flow", "Stage distribution",
                "Content maturity", "Playlist churn", "Popularity vs lifecycle", "Data quality"])


def show(fig, h=380):
    fig.update_layout(height=h, margin=dict(l=10, r=10, t=50, b=10))
    st.plotly_chart(fig, use_container_width=True)


fmt = lambda v, f="{:.1f}": "n/a" if v is None or v != v else f.format(v)

# ------------------------------------------------------------------- Overview
with tabs[0]:
    c = st.columns(3)
    c[0].metric("Average days on playlist", fmt(k["avg_days_on_playlist"]),
                help=f"Median {fmt(k['median_days_on_playlist'])} days. Heavily right-skewed.")
    c[1].metric("Entry-to-peak time (days)", fmt(k["avg_entry_to_peak_days"]),
                help=f"Median {fmt(k['median_entry_to_peak_days'])} days.")
    c[2].metric("Playlist churn rate (daily)", fmt(k["avg_daily_churn_rate"] * 100, "{:.2f}%"),
                help=f"≈ {fmt(k['avg_daily_entries'], '{:.2f}')} new entries per day of 50 slots.")
    c = st.columns(3)
    c[0].metric("Retention Stability Index", fmt(k["retention_stability_index"], "{:.3f}"),
                help="(1 − daily churn) × (1 − mean |rank move| / 49), averaged over days. 1 = frozen chart.")
    c[1].metric("Explicit lifecycle score", fmt(k["explicit_lifecycle_score"], "{:.2f}"),
                help="Mean days on chart: explicit ÷ clean. >1 means explicit songs last longer.")
    c[2].metric("Single vs album longevity ratio", fmt(k["single_vs_album_longevity_ratio"], "{:.2f}"),
                help="Mean days on chart: singles ÷ album tracks.")
    left, right = st.columns(2)
    with left:
        fig = px.histogram(songs, x="days_on_playlist", nbins=40, log_y=True,
                           title="How long do songs survive? (songs, log scale)",
                           labels={"days_on_playlist": "Days on Top 50"})
        show(fig)
    with right:
        g = np.arange(1, int(songs["days_on_playlist"].max()) + 1)
        surv = [(songs["days_on_playlist"] >= x).mean() for x in g]
        fig = px.line(x=g, y=surv, title="Survival curve: share of songs lasting ≥ N days",
                      labels={"x": "Days on Top 50", "y": "Share of songs"})
        show(fig)
    st.subheader("Longest-lived songs")
    st.dataframe(songs.sort_values("days_on_playlist", ascending=False).head(15)[
        ["song_name", "artist_name", "days_on_playlist", "peak_position", "entry_date", "exit_date",
         "dominant_stage", "explicit_label", "album_type"]], use_container_width=True, hide_index=True)

# ---------------------------------------------------------- Lifecycle timeline
with tabs[1]:
    st.markdown("Follow one or more songs from entry to exit. Rank 1 is at the top.")
    opts = songs.sort_values("days_on_playlist", ascending=False)
    label = dict(zip(opts["song_id"], opts["song_name"] + " — " + opts["artist_name"]
                     + " (" + opts["days_on_playlist"].astype(str) + "d)"))
    chosen = st.multiselect("Songs (up to 5)", list(label), default=list(label)[:1],
                            format_func=label.get, max_selections=5)
    if chosen:
        sub = daily[daily["song_id"].isin(chosen)].copy()
        sub["label"] = sub["song_id"].map(label)
        fig = px.line(sub, x="date", y="position", color="label", title="Chart position over time")
        fig.update_yaxes(autorange="reversed", range=[50, 1], title="Position")
        fig.update_xaxes(range=[pd.Timestamp(start), pd.Timestamp(end)])
        show(fig, 420)
        one = sub[sub["song_id"] == chosen[0]].sort_values("date")
        fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08,
                            subplot_titles=(f"Lifecycle stages: {label[chosen[0]]}", "Popularity score"))
        for st_name in STAGES:
            p = one[one["stage"] == st_name]
            if len(p):
                fig.add_trace(go.Scatter(x=p["date"], y=p["position"], mode="markers", name=st_name,
                                         marker=dict(color=STAGE_COLORS[st_name], size=7)), row=1, col=1)
        fig.add_trace(go.Scatter(x=one["date"], y=one["popularity"], mode="lines", name="Popularity",
                                 line=dict(color="#4C78A8")), row=2, col=1)
        fig.update_yaxes(autorange="reversed", row=1, col=1, title="Position")
        show(fig, 520)
        r = songs[songs["song_id"] == chosen[0]].iloc[0]
        st.info(f"**Entry** {r.entry_date:%d %b %Y} at #{r.entry_position} · **Peak** #{r.peak_position} "
                f"after {r.time_to_peak_days} days · **Exit** {r.exit_date:%d %b %Y} at #{r.exit_position} · "
                f"**{r.days_on_playlist}** days on chart over {r.chart_runs} run(s)")

# ----------------------------------------------------------- Entry vs exit flow
with tabs[2]:
    if churn.empty:
        st.info("Need at least two snapshots.")
    else:
        grain = st.radio("Aggregate by", ["Day", "Week", "Month"], horizontal=True, index=1)
        rule = {"Day": "D", "Week": "W", "Month": "MS"}[grain]
        f = churn.set_index("date")[["entries", "exits", "new_to_chart", "reentries"]].resample(rule).sum().reset_index()
        fig = go.Figure()
        fig.add_bar(x=f["date"], y=f["entries"], name="Entries", marker_color="#54A24B")
        fig.add_bar(x=f["date"], y=-f["exits"], name="Exits", marker_color="#E45756")
        fig.add_trace(go.Scatter(x=f["date"], y=f["entries"] - f["exits"], name="Net", line=dict(color="black", width=1)))
        fig.update_layout(barmode="relative", title=f"Songs entering and leaving the Top 50 ({grain.lower()})")
        show(fig)
        a, b = st.columns(2)
        with a:
            m = f.melt("date", ["new_to_chart", "reentries"], var_name="type", value_name="songs")
            m["type"] = m["type"].map({"new_to_chart": "First-ever entry", "reentries": "Re-entry"})
            show(px.bar(m, x="date", y="songs", color="type", title="First-time entries vs re-entries"))
        with b:
            e = songs.melt(value_vars=["entry_position", "exit_position"], var_name="when", value_name="position")
            e["when"] = e["when"].map({"entry_position": "Entry", "exit_position": "Last day on chart"})
            show(px.histogram(e, x="position", color="when", barmode="overlay", nbins=25, opacity=0.65,
                              title="Where songs enter and where they leave"))
        st.caption("Exits and entries are measured between consecutive available snapshots; after the 4 "
                   "missing dates the comparison spans two calendar days.")

# --------------------------------------------------------- Stage distribution
with tabs[3]:
    a, b = st.columns([3, 2])
    with a:
        dm = daily_stage.assign(month=daily_stage["date"].dt.to_period("M").astype(str))
        sh = dm.groupby(["month", "stage"]).size().reset_index(name="n")
        sh["share"] = sh["n"] / sh.groupby("month")["n"].transform("sum")
        show(px.bar(sh, x="month", y="share", color="stage", color_discrete_map=STAGE_COLORS,
                    category_orders={"stage": STAGES}, title="Stage mix of chart slots by month"))
    with b:
        dom = songs["dominant_stage"].value_counts().reindex(STAGES).dropna().reset_index()
        dom.columns = ["stage", "songs"]
        show(px.pie(dom, names="stage", values="songs", hole=0.5, color="stage",
                    color_discrete_map=STAGE_COLORS, title="Songs by dominant stage"))
    st.dataframe(songs.groupby("dominant_stage").agg(
        songs=("song_id", "count"), median_days=("days_on_playlist", "median"),
        median_peak=("peak_position", "median"), pct_explicit=("is_explicit", "mean"),
        pct_single=("album_type", lambda s: (s == "single").mean())).reindex(STAGES).dropna(how="all").round(2),
        use_container_width=True)
    with st.expander("How stages are defined"):
        st.markdown("""
- **New Entry** – first 7 days after a song's first appearance (songs already charting on day 1 are not 'new').
- **Peak** – 7-day median rank in the Top 10 (Top-10 stability).
- **Growth** – 3-day average rank improved by ≥ 2 places versus 3 days earlier.
- **Decline** – 3-day average rank worsened by ≥ 2 places versus 3 days earlier.
- **Mature** – none of the above: stable mid-rank.
Priority order: New Entry → Peak → Growth → Decline → Mature.""")

# ------------------------------------------------------------ Content maturity
with tabs[4]:
    pool = base
    dim = st.radio("Compare by", ["Explicit vs clean", "Single vs album", "Song duration", "Album size"],
                   horizontal=True)
    col = {"Explicit vs clean": "explicit_label", "Single vs album": "album_type",
           "Song duration": "duration_bin", "Album size": "album_size_bin"}[dim]
    pool = pool.assign(**{col: pool[col].astype(str)})
    metric = st.selectbox("Metric", ["days_on_playlist", "time_to_peak_days", "peak_position",
                                     "share_top10", "rank_volatility", "continuity"], format_func=lambda x: x.replace("_", " "))
    a, b = st.columns(2)
    with a:
        show(px.box(pool, x=col, y=metric, points="outliers", color=col, title=f"{metric.replace('_', ' ')} by {dim.lower()}"))
    with b:
        t = pool.groupby(col).agg(songs=("song_id", "count"), mean_days=("days_on_playlist", "mean"),
                                  median_days=("days_on_playlist", "median"),
                                  mean_peak=("peak_position", "mean"),
                                  mean_ttp=("time_to_peak_days", "mean"),
                                  top10_share=("share_top10", "mean"),
                                  volatility=("rank_volatility", "mean")).round(2)
        st.dataframe(t, use_container_width=True)
        if len(pool) > 5:
            rho = pool[["duration_s", "days_on_playlist"]].corr(method="spearman").iloc[0, 1]
            rho2 = pool[["total_tracks", "days_on_playlist"]].corr(method="spearman").iloc[0, 1]
            st.caption(f"Spearman ρ: duration vs days = {rho:.2f}; album size vs days = {rho2:.2f}")
    fig = px.scatter(pool, x="duration_s", y="days_on_playlist", color="explicit_label", opacity=0.6,
                     hover_data=["song_name", "artist_name"], title="Song duration vs retention",
                     labels={"duration_s": "Duration (s)", "days_on_playlist": "Days on playlist"})
    show(fig)

# ---------------------------------------------------------------- Playlist churn
with tabs[5]:
    if churn.empty or monthly.empty:
        st.info("Need at least two snapshots.")
    else:
        a, b = st.columns(2)
        with a:
            show(px.bar(monthly, x="month", y=monthly["avg_churn"] * 100, title="Average daily churn by month (%)",
                        labels={"y": "Churn %"}))
        with b:
            show(px.line(monthly, x="month", y="rsi", markers=True, title="Retention Stability Index by month"))
        a, b = st.columns(2)
        with a:
            wd = churn.groupby("weekday")["churn_rate"].mean().reindex(
                ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]).reset_index()
            show(px.bar(wd, x="weekday", y=wd["churn_rate"] * 100, title="Churn by weekday (%)", labels={"y": "Churn %"}))
        with b:
            r = churn.assign(roll=churn["entries"].rolling(28, min_periods=7).mean())
            fig = px.line(r, x="date", y="roll", title="28-day rolling average of daily entries")
            show(fig)
        st.subheader("Highest-churn days")
        st.dataframe(churn.sort_values("churn_rate", ascending=False).head(10)[
            ["date", "entries", "new_to_chart", "reentries", "churn_rate", "mean_abs_rank_change"]],
            use_container_width=True, hide_index=True)
        vol = churn["churn_rate"].std()
        st.caption(f"Stability vs volatility: mean churn {churn['churn_rate'].mean():.1%}, std {vol:.1%}; "
                   f"{(churn['entries'] == 0).mean():.0%} of days had no new entries.")

# --------------------------------------------------- Popularity vs lifecycle
with tabs[6]:
    comp = base
    arc_src = daily[daily["song_id"].isin(comp["song_id"])]
    arc = arc_src[arc_src["age_days"] <= 120].groupby("age_days")["popularity"].agg(["mean", "count"]).reset_index()
    arc = arc[arc["count"] >= 10]
    a, b = st.columns(2)
    with a:
        show(px.line(arc, x="age_days", y="mean", title="Average popularity by days since entry",
                     labels={"age_days": "Days since entry", "mean": "Popularity"}))
    with b:
        ps = daily_stage.groupby("stage")["popularity"].mean().reindex(STAGES).dropna().reset_index()
        show(px.bar(ps, x="stage", y="popularity", color="stage", color_discrete_map=STAGE_COLORS,
                    title="Mean popularity by lifecycle stage"))
    a, b = st.columns(2)
    with a:
        show(px.histogram(comp, x="days_to_pop_peak", nbins=40, title="Days from entry to peak popularity"))
    with b:
        show(px.scatter(comp, x="pop_mean", y="days_on_playlist", color="explicit_label", opacity=0.6,
                        hover_data=["song_name", "artist_name"], title="Average popularity vs days on chart"))
    st.caption(f"Median popularity growth entry→peak: {comp['pop_growth'].median():.1f} pts · "
               f"median decay peak→exit: {comp['pop_decay'].median():.1f} pts · "
               f"median days to popularity peak: {comp['days_to_pop_peak'].median():.0f}")

# ----------------------------------------------------------------- Data quality
with tabs[7]:
    st.json({k: v for k, v in quality.items()})
    st.download_button("Download song lifecycles (CSV)", songs.to_csv(index=False).encode(),
                       "song_lifecycles.csv", "text/csv")
    st.download_button("Download daily churn (CSV)", churn.to_csv(index=False).encode(),
                       "daily_churn.csv", "text/csv")
