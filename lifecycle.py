"""
lifecycle.py - core analytics for the Spain Top 50 lifecycle project.

Pure pandas/numpy so it can be used by the analysis script and the Streamlit app.
"""
import io
import re
import unicodedata

import numpy as np
import pandas as pd

STAGES = ["New Entry", "Growth", "Peak", "Mature", "Decline"]
STAGE_COLORS = {
    "New Entry": "#4C78A8",
    "Growth": "#54A24B",
    "Peak": "#F58518",
    "Mature": "#9D9DA1",
    "Decline": "#E45756",
}

# ------------------------------------------------------------------ cleaning
def _norm_text(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"\s+", " ", s).strip().casefold()
    return s


def _primary_artist(a: str) -> str:
    return _norm_text(re.split(r"\s*(?:&|,| feat\.? | ft\.? | x )\s*", str(a), maxsplit=1,
                               flags=re.I)[0])


def load_clean(path_or_df):
    """Validate + normalise the raw chart file.

    Returns (daily, report). `daily` has one row per (date, song) with exactly
    50 rows per snapshot date.
    """
    if isinstance(path_or_df, pd.DataFrame):
        df = path_or_df.copy()
    else:
        src = io.BytesIO(path_or_df) if isinstance(path_or_df, (bytes, bytearray)) else path_or_df
        df = pd.read_csv(src)
    report = {"raw_rows": len(df)}
    report["unique_songs_raw_titles"] = int(df["song"].nunique())
    df["date"] = pd.to_datetime(df["date"], format="%d-%m-%Y")
    df = df.reset_index(names="file_order")

    # --- 1. exactly 50 entries per day -------------------------------------
    counts = df.groupby("date").size()
    report["dates_with_more_than_50"] = {str(d.date()): int(n) for d, n in counts[counts > 50].items()}
    report["dates_with_fewer_than_50"] = {str(d.date()): int(n) for d, n in counts[counts < 50].items()}
    # a snapshot captured twice on one date: keep the last 50 rows written (latest capture)
    df = (df.sort_values(["date", "file_order"])
            .groupby("date", group_keys=False).tail(50))
    full = pd.date_range(df["date"].min(), df["date"].max())
    report["missing_dates"] = [str(d.date()) for d in full.difference(df["date"].unique())]

    # --- 2. normalise names --------------------------------------------------
    df["song_id"] = df["song"].map(_norm_text) + " | " + df["artist"].map(_primary_artist)
    df["popularity"] = df["popularity"].replace(0, np.nan)  # 0 = failed API lookup
    report["zero_popularity_rows_set_to_nan"] = int(df["popularity"].isna().sum())

    # one row per (date, song_id): keep best rank if a title+primary-artist clash occurs
    before = len(df)
    df = df.sort_values(["date", "position"]).drop_duplicates(["date", "song_id"])
    report["same_day_duplicate_rows_dropped"] = before - len(df)

    # canonical display attributes = most frequent value per song_id
    mode = lambda s: s.mode().iloc[0]
    attrs = df.groupby("song_id").agg(
        song_name=("song", mode), artist_name=("artist", mode),
        is_explicit=("is_explicit", mode), album_type=("album_type", mode),
        total_tracks=("total_tracks", "median"), duration_ms=("duration_ms", "median"),
        album_cover_url=("album_cover_url", mode))
    df = df.drop(columns=["song", "artist", "is_explicit", "album_type", "total_tracks",
                          "duration_ms", "album_cover_url"]).join(attrs, on="song_id")
    report["unique_songs_normalised"] = int(df["song_id"].nunique())

    df = df.sort_values(["date", "position"]).reset_index(drop=True)
    snap = {d: i for i, d in enumerate(sorted(df["date"].unique()))}
    df["snap_idx"] = df["date"].map(snap)  # index among *available* snapshots
    report["snapshots"] = len(snap)
    report["rows_clean"] = len(df)
    report["all_days_have_50"] = bool((df.groupby("date").size() == 50).all())
    return df, report


# ------------------------------------------------------------ stage labelling
def add_stages(daily, new_days=7, top_n=10, trend_pos=2.0):
    """Label each song-day with a lifecycle stage.

    New Entry : day 1-7 since the song's first appearance (true entries only)
    Peak      : rolling 7-obs median rank <= 10 (Top-10 stability)
    Growth    : 3-obs mean rank improved by >= trend_pos places vs 3 obs earlier
    Decline   : 3-obs mean rank worsened by >= trend_pos places vs 3 obs earlier
    Mature    : everything else (stable mid-rank)
    """
    d = daily.sort_values(["song_id", "date"]).copy()
    g = d.groupby("song_id")["position"]
    d["roll_med7"] = g.transform(lambda s: s.rolling(7, min_periods=1).median())
    r3 = g.transform(lambda s: s.rolling(3, min_periods=1).mean())
    d["_r3"] = r3
    d["trend"] = (d["_r3"] - d.groupby("song_id")["_r3"].shift(3)).fillna(0.0)
    first = d.groupby("song_id")["date"].transform("min")
    d["age_days"] = (d["date"] - first).dt.days + 1
    data_start = d["date"].min()
    true_entry = first > data_start  # song was not already charting on day 1

    stage = np.full(len(d), "Mature", dtype=object)
    stage[(d["trend"] >= trend_pos).to_numpy()] = "Decline"
    stage[(d["trend"] <= -trend_pos).to_numpy()] = "Growth"
    stage[(d["roll_med7"] <= top_n).to_numpy()] = "Peak"
    stage[((d["age_days"] <= new_days) & true_entry).to_numpy()] = "New Entry"
    d["stage"] = stage
    return d.drop(columns="_r3").sort_values(["date", "position"]).reset_index(drop=True)


# ------------------------------------------------------------- song lifecycles
def build_songs(daily):
    """One row per song: entry/exit, duration, peak, time-to-peak, popularity arc."""
    d = daily.sort_values(["song_id", "date"])
    data_start, data_end = d["date"].min(), d["date"].max()
    rows = []
    for sid, g in d.groupby("song_id", sort=False):
        pos = g["position"].to_numpy()
        dates = g["date"]
        entry, exit_ = dates.iloc[0], dates.iloc[-1]
        peak = int(pos.min())
        first_peak_date = dates.iloc[int(np.argmax(pos == peak))]
        pop = g["popularity"]
        pop_valid = pop.dropna()
        if len(pop_valid) >= 2:
            dd = (g.loc[pop_valid.index, "date"] - entry).dt.days.to_numpy()
            slope = np.polyfit(dd, pop_valid.to_numpy(), 1)[0] if dd.std() > 0 else np.nan
        else:
            slope = np.nan
        if len(pop_valid):
            pk_pop_date = g.loc[pop_valid.idxmax(), "date"]
            t_pop_peak = (pk_pop_date - entry).days
        else:
            t_pop_peak = np.nan
        runs = 1 + int((np.diff(g["snap_idx"].to_numpy()) > 1).sum())
        stages = g["stage"].value_counts()
        rows.append(dict(
            song_id=sid, song_name=g["song_name"].iloc[0], artist_name=g["artist_name"].iloc[0],
            is_explicit=bool(g["is_explicit"].iloc[0]), album_type=g["album_type"].iloc[0],
            total_tracks=g["total_tracks"].iloc[0], duration_s=g["duration_ms"].iloc[0] / 1000,
            entry_date=entry, exit_date=exit_, days_on_playlist=len(g),
            span_days=(exit_ - entry).days + 1, chart_runs=runs,
            entry_position=int(pos[0]), exit_position=int(pos[-1]),
            peak_position=peak, first_peak_date=first_peak_date,
            time_to_peak_days=(first_peak_date - entry).days,
            mean_position=float(pos.mean()),
            share_top10=float((pos <= 10).mean()), days_top10=int((pos <= 10).sum()),
            rank_volatility=float(np.abs(np.diff(pos)).mean()) if len(pos) > 1 else np.nan,
            pop_entry=pop_valid.iloc[0] if len(pop_valid) else np.nan,
            pop_peak=pop_valid.max() if len(pop_valid) else np.nan,
            pop_last=pop_valid.iloc[-1] if len(pop_valid) else np.nan,
            pop_mean=pop_valid.mean() if len(pop_valid) else np.nan,
            pop_slope_per_30d=slope * 30 if slope == slope else np.nan,
            days_to_pop_peak=t_pop_peak,
            dominant_stage=stages.idxmax(), exit_stage=g["stage"].iloc[-1],
            left_censored=entry == data_start, right_censored=exit_ == data_end,
        ))
    s = pd.DataFrame(rows)
    s["completed"] = ~(s["left_censored"] | s["right_censored"])
    s["continuity"] = s["days_on_playlist"] / s["span_days"]
    s["pop_decay"] = s["pop_peak"] - s["pop_last"]
    s["pop_growth"] = s["pop_peak"] - s["pop_entry"]
    s["entry_month"] = s["entry_date"].dt.to_period("M").astype(str)
    s["duration_bin"] = pd.cut(s["duration_s"], [0, 150, 180, 210, 240, 1000],
                               labels=["<2:30", "2:30-3:00", "3:00-3:30", "3:30-4:00", "4:00+"])
    s["album_size_bin"] = pd.cut(s["total_tracks"], [0, 1, 4, 12, 100],
                                 labels=["1 (single)", "2-4 (EP)", "5-12", "13+"])
    s["explicit_label"] = np.where(s["is_explicit"], "Explicit", "Clean")
    return s


# ------------------------------------------------------------------- churn
def churn_table(daily):
    """Daily entries/exits between consecutive available snapshots."""
    dates = sorted(daily["date"].unique())
    sets = {d: set(g["song_id"]) for d, g in daily.groupby("date")}
    pos = {d: g.set_index("song_id")["position"] for d, g in daily.groupby("date")}
    seen, recs = set(sets[dates[0]]), []
    for prev, cur in zip(dates[:-1], dates[1:]):
        a, b = sets[prev], sets[cur]
        entered, exited = b - a, a - b
        new_ever = {s for s in entered if s not in seen}
        retained = list(a & b)
        move = (pos[cur].loc[retained] - pos[prev].loc[retained]).abs() if retained else pd.Series(dtype=float)
        n_cur = len(b)
        churn = len(entered) / n_cur if n_cur else np.nan
        mac = float(move.mean()) if len(move) else np.nan
        recs.append(dict(
            date=cur, n_songs=n_cur, entries=len(entered), exits=len(exited),
            new_to_chart=len(new_ever), reentries=len(entered) - len(new_ever),
            churn_rate=churn, mean_abs_rank_change=mac,
            gap_days=(cur - prev).days,
            retention_stability=(1 - churn) * (1 - mac / 49) if mac == mac else np.nan))
        seen |= b
    c = pd.DataFrame(recs)
    c["month"] = c["date"].dt.to_period("M").astype(str)
    c["weekday"] = c["date"].dt.day_name()
    return c


def monthly_rotation(churn):
    m = churn.groupby("month").agg(
        days=("date", "count"), avg_entries=("entries", "mean"), avg_churn=("churn_rate", "mean"),
        churn_sd=("churn_rate", "std"), avg_rank_move=("mean_abs_rank_change", "mean"),
        rsi=("retention_stability", "mean"), new_to_chart=("new_to_chart", "sum"),
        reentries=("reentries", "sum")).reset_index()
    m["churn_cv"] = m["churn_sd"] / m["avg_churn"]
    return m


# --------------------------------------------------------------------- KPIs
def compute_kpis(songs, churn, completed_only=True):
    s = songs[songs["completed"]] if completed_only and songs["completed"].any() else songs
    ex, cl = s[s["is_explicit"]], s[~s["is_explicit"]]
    sg, al = s[s["album_type"] == "single"], s[s["album_type"] != "single"]
    r = lambda a, b: float(a / b) if b and b == b else np.nan
    return {
        "avg_days_on_playlist": float(s["days_on_playlist"].mean()),
        "median_days_on_playlist": float(s["days_on_playlist"].median()),
        "avg_entry_to_peak_days": float(s["time_to_peak_days"].mean()),
        "median_entry_to_peak_days": float(s["time_to_peak_days"].median()),
        "avg_daily_churn_rate": float(churn["churn_rate"].mean()) if len(churn) else np.nan,
        "avg_daily_entries": float(churn["entries"].mean()) if len(churn) else np.nan,
        "retention_stability_index": float(churn["retention_stability"].mean()) if len(churn) else np.nan,
        "explicit_lifecycle_score": r(ex["days_on_playlist"].mean(), cl["days_on_playlist"].mean()),
        "single_vs_album_longevity_ratio": r(sg["days_on_playlist"].mean(), al["days_on_playlist"].mean()),
        "n_songs": int(len(s)),
    }
