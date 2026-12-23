# Content Maturity, Release Lifecycle & Playlist Rotation Analysis of Spain Top 50 Songs

An interactive Streamlit dashboard and research project analysing how songs enter, stay on and leave Spain's daily Top 50 playlist, prepared for Atlantic Recording Corporation.

**Live dashboard:** https://spain-top50-playlist-lifecycle.streamlit.app/

---

## Project overview

Atlantic has daily Top 50 playlist data for Spain but little insight into how long songs survive, whether the playlist favours fresh or mature tracks, and how song attributes affect entry speed and exit. This project builds that lifecycle view from the daily data.

It answers five questions:

1. How long do songs typically survive on Spain's Top 50?
2. Does the playlist favour fresh releases or mature tracks?
3. How do song attributes affect entry speed and exit rate?
4. Does explicit content mature differently from clean content?
5. How do single and album tracks behave across their lifecycle?

## Dataset

`Atlantic_Spain.csv` holds one row per song per day.

| Column | Description |
|---|---|
| `date` | Date of the playlist snapshot |
| `position` | Playlist rank (1 to 50) |
| `song` | Song title |
| `artist` | Artist(s) |
| `popularity` | Popularity score (0 to 100) |
| `duration_ms` | Song length in milliseconds |
| `album_type` | Single or album |
| `total_tracks` | Number of tracks on the album |
| `is_explicit` | Explicit content flag |
| `album_cover_url` | Album artwork URL |

The raw file has 27,800 rows covering 555 daily snapshots from 18 May 2024 to 27 November 2025.

## Methodology

**1. Data validation and normalisation**
- Exactly 50 entries per day. The snapshot for 01-03-2025 was captured twice (100 rows), so the later 50-row capture is kept.
- Four calendar dates have no snapshot: 14 Mar, 25 Mar, 11 Jul and 13 Aug 2025.
- Song and artist names are normalised (case, accents, spacing). A song is identified by its normalised title plus primary artist, giving 544 unique songs.
- A popularity of 0 looks like a failed lookup and is treated as missing.

**2. Song lifecycle construction.** For each song: entry date, exit date, total days on the playlist, peak position and time to peak.

**3. Lifecycle stage classification.** Every song-day is labelled, in priority order:

| Stage | Rule |
|---|---|
| New Entry | First 7 days after a true first appearance |
| Peak | 7-day median rank within the Top 10 |
| Growth | 3-day average rank improved by at least 2 places versus 3 days earlier |
| Decline | 3-day average rank worsened by at least 2 places |
| Mature | Everything else (stable mid-rank) |

The stage thresholds are analyst choices, as the brief does not fix them.

**4. Rotation and churn.** Daily entries and exits, churn rate, rank movement and a stability measure, compared by day, week and month.

**5. Content attributes.** Explicit vs clean, single vs album, song length and album size, tested with Mann-Whitney and Spearman statistics.

**6. Censoring.** Songs already charting on the first day, or still charting on the last day, have cut-off lifetimes. KPIs therefore use completed lifecycles by default, and the dashboard has a checkbox to switch this.

## Key performance indicators

| KPI | Definition |
|---|---|
| Average Days on Playlist | Mean days present (completed lifecycles) |
| Entry-to-Peak Time | Days from first appearance to first day at peak position |
| Playlist Churn Rate | Songs entering today that were not in the previous snapshot, divided by 50 |
| Retention Stability Index | (1 − churn) × (1 − mean absolute rank move ÷ 49), averaged over days |
| Explicit Content Lifecycle Score | Mean days on chart of explicit songs ÷ clean songs |
| Single vs Album Longevity Ratio | Mean days on chart of singles ÷ album tracks |

## Headline findings

- **Two-speed chart.** The median completed song stays about 10.5 days (mean 45.6), and about 40% of all songs leave within a week. Yet daily churn is only about 3.3%, so a stable core sits beside a fast-turnover fringe.
- **Success is decided early.** Over half of songs reach their best position within a day of entering.
- **Singles beat album tracks.** Singles last about 1.73 times as long (statistically significant).
- **Explicit content is not a handicap.** No significant difference in lifespan between explicit and clean songs.
- **Fresh at the top, catalogue lower down.** The Top 10 is almost entirely recent songs, while catalogue songs hold about a third of positions 26 to 50.
- Larger albums and songs shorter than 2:30 retain less well.

The full analysis, figures and recommendations are in the research paper.

## Dashboard features

**Filters (sidebar):** date range, explicit content (all / explicit only / clean only), album type, lifecycle stage, and a completed-lifecycles-only option.

**Tabs:**

| Tab | What it shows |
|---|---|
| Overview | KPI cards, song lifetime distribution, survival curve, longest-lived songs |
| Lifecycle timeline | Rank and popularity of up to five chosen songs from entry to exit |
| Entry vs exit flow | Songs entering and leaving by day, week or month; first-time entries vs re-entries |
| Stage distribution | Lifecycle stage mix by month and by dominant stage |
| Content maturity | Explicit vs clean, single vs album, song length and album size comparisons |
| Playlist churn | Churn and stability by month and weekday, highest-churn days |
| Popularity vs lifecycle | Popularity arc after entry and by stage |
| Data quality | Validation results and CSV downloads |

## Repository structure

```
app.py               Streamlit dashboard
lifecycle.py         Cleaning, lifecycle stages, song lifecycles, churn and KPIs
Atlantic_Spain.csv   Input data (keep in the same folder as app.py)
requirements.txt     Python libraries
README.md            This file
```

## Run locally

Requires Python 3.9 or later.

```bash
# 1. Create and activate a virtual environment
python -m venv venv
venv\Scripts\activate          # Windows
source venv/bin/activate       # macOS / Linux

# 2. Install the libraries
pip install -r requirements.txt

# 3. Start the dashboard
streamlit run app.py
```

The app opens in your browser. It reads `Atlantic_Spain.csv` from the same folder as `app.py`.

## Limitations

- The data has no release dates, stream counts or genre, so "age" means time on the chart, not time since release.
- The window is 18 months, so the longest-running songs are truncated and seasonality rests on one yearly cycle.
- Stage rules use fixed thresholds and are heuristics.
- Findings are associations, not proven causes. Artist strength may confound attribute effects.
- The data covers Spain only, so comparisons with other markets cannot be tested.
