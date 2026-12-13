"""Spatial structure of Vrain station rainfall: correlation, covariance, distance and clusters.

Uses only the training years (split == "train", 2021-2022) so that nothing here is chosen
with data that later evaluates a model. Public outputs are aggregates; the station-to-cluster
table stays in data/operational/ (outside Git) because station positions are private.

    .venv/bin/python -X utf8 scripts/station_spatial_analysis.py
"""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import leaves_list, linkage
from sklearn.cluster import AgglomerativeClustering, KMeans

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/operational/PBL6_TRAM_GIO_ERA5_CAP_NHAT_2026_11_28.parquet"
PUBLIC = ROOT / "reports/station_spatial_2026_12_13"
PRIVATE = ROOT / "data/operational/station_spatial_2026_12_13"
TOLERANCE = 0.20          # the 20 % rule: every station within ±20 % of its cluster mean
MIN_FULL_DAYS = 365       # same cohort rule as the daily branch (57 stations)
MIN_WET_DAYS = 30
INK, MUTED, GRID = "#1f2a33", "#5b6b76", "#d9dee2"
BLUE, BLUE_LIGHT, RED = "#2a6fb0", "#9cc3e6", "#b8433a"


def load(path):
    cols = ["station_id", "latitude", "longitude", "period_end_vn", "rain_mm", "split"]
    frame = pd.read_parquet(path, columns=cols)
    frame = frame[frame["split"] == "train"]
    hourly = frame.pivot_table(index="period_end_vn", columns="station_id", values="rain_mm").sort_index()
    where = frame.groupby("station_id")[["latitude", "longitude"]].first()
    return hourly, where


def daily_totals(hourly):
    """24 h totals ending 19:00 local time; a day counts only when all 24 hours are present."""
    shifted = hourly.copy()
    shifted.index = (shifted.index - pd.Timedelta(hours=19, minutes=59)).floor("D") + pd.Timedelta(days=1)
    total = shifted.groupby(level=0).sum(min_count=24)
    count = shifted.notna().groupby(level=0).sum()
    return total.where(count == 24)


def distances_km(where):
    lat, lon = np.deg2rad(where["latitude"].to_numpy()), np.deg2rad(where["longitude"].to_numpy())
    cos_angle = (np.sin(lat[:, None]) * np.sin(lat) +
                 np.cos(lat[:, None]) * np.cos(lat) * np.cos(lon[:, None] - lon))
    return 6371.0 * np.arccos(np.clip(cos_angle, -1, 1))


def plane_km(where):
    lat0 = np.deg2rad(where["latitude"].mean())
    return np.c_[(where["longitude"] - where["longitude"].mean()) * 111.32 * np.cos(lat0),
                 (where["latitude"] - where["latitude"].mean()) * 110.57]


def climate(daily):
    valid = daily.notna().sum()
    return pd.DataFrame({
        "rain_mm_per_year": daily.mean() * 365.25,
        "wet_day_share": (daily >= 1).sum() / valid,
    })


def cluster_check(labels, clim):
    rows = []
    for c in np.unique(labels):
        part = clim[labels == c]
        ratio = (part / part.mean() - 1).abs()
        rows.append(dict(cluster=int(c), stations=len(part),
                         mean_rain_mm_per_year=round(part["rain_mm_per_year"].mean()),
                         max_dev_rain_pct=round(100 * ratio["rain_mm_per_year"].max(), 1),
                         max_dev_wet_share_pct=round(100 * ratio["wet_day_share"].max(), 1),
                         stations_over_20pct=int((ratio > TOLERANCE).any(axis=1).sum())))
    return pd.DataFrame(rows)


def style(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.yaxis.label.set_color(INK)
    ax.xaxis.label.set_color(INK)
    ax.grid(True, color=GRID, linewidth=0.6, alpha=0.7)
    ax.set_axisbelow(True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, default=SOURCE)
    args = parser.parse_args()
    PUBLIC.mkdir(parents=True, exist_ok=True)
    PRIVATE.mkdir(parents=True, exist_ok=True)

    hourly, where = load(args.source)
    daily = daily_totals(hourly)
    keep = daily.columns[(daily.notna().sum() >= MIN_FULL_DAYS) & ((daily >= 1).sum() >= MIN_WET_DAYS)]
    daily, hourly, where = daily[keep], hourly[keep], where.loc[keep]
    n = len(keep)
    dist = distances_km(where)
    corr_d = daily.corr(min_periods=200).to_numpy()
    corr_h = hourly.corr(min_periods=2000).to_numpy()
    cov_d = daily.cov(min_periods=200).to_numpy()
    iu = np.triu_indices(n, 1)
    pairs = pd.DataFrame({"distance_km": dist[iu], "corr_daily": corr_d[iu], "corr_hourly": corr_h[iu]}).dropna()

    # Correlation against distance, summarised in distance bins (aggregate, no station identity).
    edges = [0, 5, 10, 15, 20, 30, 40, 60, 100]
    pairs["bin"] = pd.cut(pairs["distance_km"], edges, right=False)
    binned = pairs.groupby("bin", observed=True).agg(
        pairs=("distance_km", "size"), median_corr_daily=("corr_daily", "median"),
        median_corr_hourly=("corr_hourly", "median")).round(3)
    binned.index = [f"{int(b.left)}–{int(b.right)}" for b in binned.index]
    binned.to_csv(PUBLIC / "correlation_by_distance.csv", index_label="distance_km")

    # e-folding distance of a simple exponential fit r(d) = r0 * exp(-d / L)
    fits = {}
    for key in ("corr_daily", "corr_hourly"):
        ok = pairs[key] > 0.02
        slope, intercept = np.polyfit(pairs.loc[ok, "distance_km"], np.log(pairs.loc[ok, key]), 1)
        fits[key] = dict(r0=round(float(np.exp(intercept)), 3), length_km=round(float(-1 / slope), 1))

    # Clusters. Climate is computed from the training years only.
    clim = climate(daily)
    xy = plane_km(where)
    z_clim = np.c_[xy / xy.std(),
                   (np.log(clim["rain_mm_per_year"]) - np.log(clim["rain_mm_per_year"]).mean())
                   / np.log(clim["rain_mm_per_year"]).std(),
                   (clim["wet_day_share"] - clim["wet_day_share"].mean()) / clim["wet_day_share"].std()]
    summary_rows, tables = [], {}
    for k in (8, 9):
        for name, labels in (
                ("vi_tri", KMeans(k, n_init=50, random_state=0).fit_predict(xy)),
                ("vi_tri_va_mua", AgglomerativeClustering(n_clusters=k, linkage="ward").fit_predict(z_clim))):
            table = cluster_check(labels, clim)
            tables[(name, k)] = (labels, table)
            summary_rows.append(dict(method=name, k=k, stations_over_20pct=int(table["stations_over_20pct"].sum()),
                                     worst_rain_dev_pct=float(table["max_dev_rain_pct"].max())))
    first_ok = None
    for k in range(2, 30):
        labels = AgglomerativeClustering(n_clusters=k, linkage="ward").fit_predict(z_clim)
        table = cluster_check(labels, clim)
        if table["stations_over_20pct"].sum() == 0:
            first_ok = dict(method="vi_tri_va_mua", k=k, single_station_clusters=int((table["stations"] == 1).sum()),
                            worst_rain_dev_pct=float(table["max_dev_rain_pct"].max()))
            tables[("vi_tri_va_mua", k)] = (labels, table)
            break
    pd.DataFrame(summary_rows).to_csv(PUBLIC / "cluster_rule_summary.csv", index=False)
    for (name, k), (labels, table) in tables.items():
        table.to_csv(PUBLIC / f"cluster_check_{name}_k{k}.csv", index=False)
        pd.DataFrame({"station_id": keep, "cluster": labels}).to_csv(PRIVATE / f"membership_{name}_k{k}.csv", index=False)

    # Figure 1: correlation and covariance matrices, stations ordered by similarity (no labels).
    order = leaves_list(linkage(np.nan_to_num(1 - corr_d), "average"))
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.8), constrained_layout=True)
    for ax, mat, title, cmap, label in (
            (axes[0], corr_d, "Tương quan mưa ngày giữa các trạm", "Blues", "hệ số tương quan"),
            (axes[1], cov_d, "Hiệp phương sai mưa ngày", "Purples", "mm²")):
        m = mat[np.ix_(order, order)]
        im = ax.imshow(m, cmap=cmap, vmin=0 if label != "mm²" else None, interpolation="nearest")
        ax.set_title(title, color=INK, fontsize=11, loc="left")
        ax.set_xticks([]); ax.set_yticks([])
        ax.set_xlabel(f"{n} trạm, sắp xếp theo mức giống nhau", color=MUTED, fontsize=9)
        bar = fig.colorbar(im, ax=ax, shrink=0.85)
        bar.set_label(label, color=MUTED, fontsize=9)
        bar.ax.tick_params(labelsize=8, colors=MUTED)
        for side in ax.spines.values():
            side.set_visible(False)
    fig.suptitle("Giai đoạn train 2021–2022, tổng mưa 24 giờ (19h → 19h)", color=MUTED, fontsize=9, x=0.01, ha="left")
    fig.savefig(PUBLIC / "01_ma_tran_tuong_quan_hiep_phuong_sai.png", dpi=180)
    plt.close(fig)

    # Figure 2: correlation against distance, daily and hourly.
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True, constrained_layout=True)
    for ax, key, title in ((axes[0], "corr_daily", "Mưa ngày"), (axes[1], "corr_hourly", "Mưa giờ")):
        ax.scatter(pairs["distance_km"], pairs[key], s=6, color=BLUE_LIGHT, alpha=0.45, linewidths=0,
                   label="một cặp trạm")
        centers = [(a + b) / 2 for a, b in zip(edges[:-1], edges[1:])]
        med = pairs.groupby("bin", observed=False)[key].median().to_numpy()
        ax.plot(centers, med, color=BLUE, linewidth=2, marker="o", markersize=5, label="trung vị theo khoảng")
        d = np.linspace(0, pairs["distance_km"].max(), 200)
        ax.plot(d, fits[key]["r0"] * np.exp(-d / fits[key]["length_km"]), color=RED, linewidth=1.5,
                linestyle="--", label=f"hàm mũ, L = {fits[key]['length_km']} km")
        ax.set_title(title, color=INK, fontsize=11, loc="left")
        ax.set_xlabel("khoảng cách giữa hai trạm (km)")
        style(ax)
        ax.legend(frameon=False, fontsize=8, labelcolor=MUTED, loc="upper right")
    axes[0].set_ylabel("hệ số tương quan")
    axes[0].set_ylim(-0.05, 1.0)
    fig.savefig(PUBLIC / "02_tuong_quan_theo_khoang_cach.png", dpi=180)
    plt.close(fig)

    # Figure 3: worst deviation per cluster against the 20 % rule.
    panels = [("vi_tri", 8, "Chỉ theo vị trí, 8 cụm"), ("vi_tri_va_mua", 8, "Vị trí + mưa, 8 cụm")]
    if first_ok:
        panels.append(("vi_tri_va_mua", first_ok["k"], f"Vị trí + mưa, {first_ok['k']} cụm"))
    fig, axes = plt.subplots(1, len(panels), figsize=(4.2 * len(panels), 3.8), sharey=True, constrained_layout=True)
    for ax, (name, k, title) in zip(np.atleast_1d(axes), panels):
        table = tables[(name, k)][1].sort_values("max_dev_rain_pct", ascending=False)
        worst = table[["max_dev_rain_pct", "max_dev_wet_share_pct"]].max(axis=1)
        colors = [RED if v > 100 * TOLERANCE else BLUE for v in worst]
        ax.bar(range(len(table)), worst, color=colors, width=0.7)
        ax.axhline(100 * TOLERANCE, color=INK, linewidth=1, linestyle="--")
        ax.text(len(table) - 0.5, 100 * TOLERANCE + 1, "giới hạn 20 %", ha="right", va="bottom", fontsize=8, color=INK)
        bad = int(table["stations_over_20pct"].sum())
        ax.set_title(f"{title}\n{bad} / {n} trạm vượt 20 %", color=INK, fontsize=10, loc="left")
        ax.set_xticks(range(len(table)))
        ax.set_xticklabels([str(s) for s in table["stations"]], fontsize=8)
        ax.set_xlabel("số trạm trong từng cụm")
        style(ax)
    np.atleast_1d(axes)[0].set_ylabel("trạm lệch nhiều nhất so với\ntrung bình cụm (%)")
    fig.savefig(PUBLIC / "03_kiem_tra_cum_20_phan_tram.png", dpi=180)
    plt.close(fig)

    result = dict(
        source=args.source.name, years="train 2021-2022", stations=n, station_pairs=int(len(pairs)),
        nearest_neighbour_km_median=round(float(np.median(np.sort(dist, 1)[:, 1])), 1),
        rain_mm_per_year_range=[round(float(clim["rain_mm_per_year"].min())), round(float(clim["rain_mm_per_year"].max()))],
        wet_day_share_range=[round(float(clim["wet_day_share"].min()), 3), round(float(clim["wet_day_share"].max()), 3)],
        exponential_fit=fits, cluster_rule=summary_rows, first_k_meeting_rule=first_ok)
    (PUBLIC / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(binned.to_string())


if __name__ == "__main__":
    main()
