"""
Tests whether the UV-vs-gas trends survive once altitude and time are controlled for.

The 2024 analysis plotted UV against each gas. But altitude drives UV, the gas
readings, and temperature all at once, so a raw scatter plot can show a trend
even if the gas has no effect on UV. This script asks: how much of each
correlation is left after removing what altitude (and time of day) explain?

Method (rank-based, so it doesn't assume linear relationships):
  1. Raw Spearman correlation of UV with each gas, aloft only.
  2. Partial Spearman correlation controlling for altitude: rank-transform UV,
     the gas and altitude, regress the first two on a cubic polynomial of
     altitude rank, and correlate the residuals.
  3. Same, but also controlling for time since telemetry start (a proxy for
     sun angle).
  4. Correlation within each flight phase (ascent, float, descent). During
     float altitude is nearly constant, so it can't be the confounder there.

Because consecutive readings are autocorrelated, 95% intervals come from a
block bootstrap (blocks of 60 rows, about 6 minutes), not from a standard
formula that assumes independent rows.

CO2 rows equal to 0 are excluded as invalid (see results/README.md, note 2).
On ascent there is one isolated zero at ~9.8 km, readings are mostly valid to
~15 km, and the last valid one is near 16.8 km. Every float reading is 0. On
descent, valid readings return intermittently from ~17.6 km. So CO2 results
cover only the lower part of the ascent and descent, and none of the float.

Usage (from the repository root):
    pip install pandas matplotlib numpy
    python scripts/altitude_controlled_analysis.py

Writes:
    results/altitude_analysis.md
    results/charts/uv_vs_gases_by_altitude.png
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "results" / "data" / "world33_flight_data.csv"
OUT_MD = ROOT / "results" / "altitude_analysis.md"
OUT_PNG = ROOT / "results" / "charts" / "uv_vs_gases_by_altitude.png"

LAUNCH_SITE_ALT_M = 1400   # above this counts as "aloft"
FLOAT_ALT_M = 23000        # float altitude threshold
BLOCK = 60                 # bootstrap block length (rows)
N_BOOT = 1000
MIN_N = 30                 # skip a subset smaller than this
RNG = np.random.default_rng(33)

GASES = [
    ("ozone_raw", "Ozone (raw, likely ppb)"),
    ("co2_ppm", "CO2 (ppm), zeros removed"),
    ("no2_ppm", "NO2 (ppm)"),
]


# ---------------------------------------------------------------- loading ----
d = pd.read_csv(DATA)
d = d[d.altitude_m > 0].copy()              # drop the all-zero telemetry packet
d["hours"] = d.time_balloon_s / 3600
d = d.sort_values("time_balloon_s").reset_index(drop=True)

floating = d[d.altitude_m > FLOAT_ALT_M]
float_start, float_end = floating.hours.min(), floating.hours.max()
d["phase"] = np.where(
    d.hours < float_start, "ascent",
    np.where(d.hours <= float_end, "float", "descent"),
)
aloft = d[d.altitude_m > LAUNCH_SITE_ALT_M].copy()


# ---------------------------------------------------------------- stats ------
def rank(x):
    return pd.Series(x).rank().to_numpy()


def spearman(x, y):
    return float(np.corrcoef(rank(x), rank(y))[0, 1])


def residualize(y, controls, degree=3):
    """Residuals of y after regressing on a polynomial of each control."""
    cols = [np.ones(len(y))]
    for c in controls:
        c = (c - c.mean()) / (c.std() or 1.0)
        cols += [c ** k for k in range(1, degree + 1)]
    X = np.column_stack(cols)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return y - X @ beta


def partial_spearman(uv, gas, controls):
    ru, rg = rank(uv), rank(gas)
    rc = [rank(c) for c in controls]
    return float(np.corrcoef(residualize(ru, rc), residualize(rg, rc))[0, 1])


def block_bootstrap_ci(stat, arrays):
    """95% CI for stat(*arrays) using a moving-block bootstrap."""
    n = len(arrays[0])
    if n < 2 * BLOCK:
        return (np.nan, np.nan)
    n_blocks = int(np.ceil(n / BLOCK))
    starts_max = n - BLOCK
    vals = []
    for _ in range(N_BOOT):
        starts = RNG.integers(0, starts_max + 1, n_blocks)
        idx = np.concatenate([np.arange(s, s + BLOCK) for s in starts])[:n]
        try:
            vals.append(stat(*[a[idx] for a in arrays]))
        except Exception:
            continue
    vals = np.array([v for v in vals if np.isfinite(v)])
    if len(vals) < N_BOOT // 2:
        return (np.nan, np.nan)
    return tuple(np.percentile(vals, [2.5, 97.5]))


def fmt(r, ci):
    if np.isnan(ci[0]):
        return f"{r:+.2f}"
    return f"{r:+.2f} [{ci[0]:+.2f}, {ci[1]:+.2f}]"


# --------------------------------------------------------------- analysis ----
rows_main, rows_phase = [], []
for col, label in GASES:
    sub = aloft[aloft.co2_ppm > 0] if col == "co2_ppm" else aloft
    uv = sub.uvs_raw.to_numpy(float)
    gas = sub[col].to_numpy(float)
    alt = sub.altitude_m.to_numpy(float)
    hrs = sub.hours.to_numpy(float)

    raw = spearman(uv, gas)
    raw_ci = block_bootstrap_ci(spearman, [uv, gas])

    p_alt = partial_spearman(uv, gas, [alt])
    p_alt_ci = block_bootstrap_ci(lambda u, g, a: partial_spearman(u, g, [a]),
                                  [uv, gas, alt])

    p_both = partial_spearman(uv, gas, [alt, hrs])
    p_both_ci = block_bootstrap_ci(
        lambda u, g, a, h: partial_spearman(u, g, [a, h]), [uv, gas, alt, hrs])

    rows_main.append((label, len(sub), fmt(raw, raw_ci),
                      fmt(p_alt, p_alt_ci), fmt(p_both, p_both_ci)))

    for phase in ["ascent", "float", "descent"]:
        ps = sub[sub.phase == phase]
        if len(ps) < MIN_N or ps[col].nunique() < 3 or ps.uvs_raw.nunique() < 3:
            rows_phase.append((label, phase, len(ps), "not enough variation"))
            continue
        u, g = ps.uvs_raw.to_numpy(float), ps[col].to_numpy(float)
        r = spearman(u, g)
        rows_phase.append((label, phase, len(ps),
                           fmt(r, block_bootstrap_ci(spearman, [u, g]))))


# ------------------------------------------------------------------ report ---
lines = [
    "# Altitude-controlled analysis",
    "",
    "*Generated by `scripts/altitude_controlled_analysis.py`. Re-run the script to "
    "regenerate; don't edit by hand.*",
    "",
    "Question: does the UV-vs-gas relationship from the 2024 analysis survive once "
    "altitude and time of day are controlled for? All values are Spearman rank "
    "correlations with UV; brackets are 95% block-bootstrap intervals.",
    "",
    "## UV vs gas, aloft only",
    "",
    "| Gas | n | Raw | Controlling for altitude | Controlling for altitude and time |",
    "|---|---|---|---|---|",
]
for label, n, a, b, c in rows_main:
    lines.append(f"| {label} | {n} | {a} | {b} | {c} |")

lines += [
    "",
    "## Within each flight phase",
    "",
    "During float, altitude is nearly constant (above 23 km), so altitude can't "
    "explain a correlation there. Time of day still can.",
    "",
    "| Gas | Phase | n | Spearman with UV |",
    "|---|---|---|---|",
]
for label, phase, n, val in rows_phase:
    lines.append(f"| {label} | {phase} | {n} | {val} |")

lines += [
    "",
    "![UV vs gases by altitude band](charts/uv_vs_gases_by_altitude.png)",
    "",
    "## How to read this",
    "",
    "- A large raw correlation that shrinks toward zero after controlling for "
    "altitude means altitude was doing the work, not the gas.",
    "- A correlation that survives both controls is worth a closer look, but it "
    "is still observational. This payload had no way to vary a gas while "
    "holding everything else fixed.",
    "- The CO2 sensor has no valid (non-zero) readings during float. On ascent "
    "there is one isolated zero at about 9.8 km, readings are mostly valid to "
    "about 15 km, and the last valid one is near 16.8 km. On descent, valid "
    "readings return intermittently from about 17.6 km. So the CO2 results rest "
    "on a small slice of the flight, with very few readings above 15 km, and "
    "say nothing about conditions at float altitude.",
    "- The ozone unit is most likely ppb, not ppm (see `results/README.md`). Rank "
    "correlations don't depend on units, but the raw values shouldn't be quoted "
    "as ppm.",
    "- Rows are autocorrelated, so the intervals are wider than a naive formula "
    "would give. They still don't account for sensor drift or calibration.",
    "",
]
OUT_MD.write_text("\n".join(lines), encoding="utf-8")


# ------------------------------------------------------------------- chart ---
bands = [
    ("below 10 km", aloft.altitude_m < 10000, "C0"),
    ("10-23 km", (aloft.altitude_m >= 10000) & (aloft.altitude_m <= FLOAT_ALT_M), "C1"),
    ("above 23 km (float)", aloft.altitude_m > FLOAT_ALT_M, "C2"),
]
fig, axes = plt.subplots(1, 3, figsize=(12, 3.9), sharey=True)
for ax, (col, label) in zip(axes, GASES):
    for name, mask, color in bands:
        sub = aloft[mask]
        if col == "co2_ppm":
            sub = sub[sub.co2_ppm > 0]
        ax.scatter(sub[col], sub.uvs_raw, s=8, alpha=0.35, lw=0,
                   color=color, label=name)
    ax.set_xlabel(label)
    ax.set_title(f"UV vs {label.split(' ')[0]}")
axes[0].set_ylabel("UV index sensor (raw)")
axes[0].legend(title="Altitude band", fontsize=8, markerscale=2)
fig.tight_layout()
OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT_PNG, dpi=160)
plt.close(fig)

print(OUT_MD.read_text(encoding="utf-8"))
print("Wrote", OUT_MD, "and", OUT_PNG)
