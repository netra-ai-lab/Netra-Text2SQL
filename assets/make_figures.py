"""README figures, drawn from the result files in results/.

    uv run --with matplotlib python assets/make_figures.py   # writes the PNGs next to this file

  pipeline.png             hero: the pipeline, with measured rates from results/bird_dev__reviser_bird
  recall_by_database.png   Figure 2: schema-linking recall per database, 445-table stress test
  linker_ablation.png      Figure 3: recall of each linker configuration, same test
  bird_by_difficulty.png   Figure 1: BIRD dev execution accuracy by difficulty, per reviser setting

Colours come from assets/brand (Netra Lab tokens).
"""

import json
import sys
import textwrap
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"
sys.path.insert(0, str(HERE / "brand"))
from brand_colors import COLOR, NEUTRALS, OURS, apply, legend_dot, ours_bar  # noqa: E402

INK = COLOR["foreground"]
MUTED = COLOR["muted"]


def _load_recall():
    rows = [json.loads(line) for line in (RESULTS / "linker_recall_mega/per_question.jsonl").read_text().splitlines()]
    summary = json.loads((RESULTS / "linker_recall_mega/summary.json").read_text())
    return rows, summary


# --- hero --------------------------------------------------------------------

def pipeline(out):
    stages = json.loads((RESULTS / "bird_dev__reviser_bird/stage_counts.json").read_text())
    n = stages["n_questions"]
    unanimous = 100 * stages["stage_counts"]["unanimous"] / n

    fig, ax = plt.subplots(figsize=(13, 5.9))
    ax.set_xlim(0, 13)
    ax.set_ylim(-0.15, 5.45)
    ax.axis("off")

    kinds = {
        "code": (COLOR["accent-maroon"], COLOR["background"]),
        "model": (OURS, INK),
        "data": (COLOR["accent-yellow"], INK),
    }

    def box(x, y, w, h, title, sub, kind):
        fill, text = kinds[kind]
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="square,pad=0", facecolor=fill,
                                    edgecolor=INK, linewidth=0.8))
        ax.text(x + w / 2, y + h * 0.66, title, ha="center", va="center", fontsize=10.5, color=text)
        ax.text(x + w / 2, y + h * 0.28, sub, ha="center", va="center", fontsize=8.3, color=text)

    def arrow(x0, y0, x1, y1, rad=0.0):
        ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle="-|>", mutation_scale=11,
                                     color=INK, linewidth=0.9, connectionstyle=f"arc3,rad={rad}"))

    def note(x, y, text, va="bottom"):
        ax.text(x, y, text, ha="center", va=va, fontsize=8.3, color=MUTED)

    h = 1.05
    # row 1: build the schema prompt
    y1 = 3.0
    box(0.1, y1, 1.8, h, "Question", "+ evidence, db id", "data")
    box(2.4, y1, 2.2, h, "Introspect", "tables, keys, FKs,\n3 values / column", "code")
    box(5.1, y1, 2.0, h, "Schema size", "rendered DDL\ntokens", "code")
    box(7.7, y1, 2.5, h, "Table linker", "embeddings, cell values,\nFK joins, token budget", "code")
    box(10.8, y1, 2.1, h, "DDL prompt", "CREATE TABLE +\ncomments", "code")
    arrow(1.9, y1 + h / 2, 2.4, y1 + h / 2)
    arrow(4.6, y1 + h / 2, 5.1, y1 + h / 2)
    arrow(7.1, y1 + h / 2, 7.7, y1 + h / 2)
    note(7.4, y1 + h / 2 + 0.08, "> 10k")
    arrow(10.2, y1 + h / 2, 10.8, y1 + h / 2)
    arrow(6.1, y1 + h, 11.85, y1 + h, rad=-0.22)
    note(8.95, y1 + h + 0.72, "\u2264 10k tokens: whole schema")

    # row 1 -> row 2: an elbow around the boxes
    y2 = 0.95
    ax.plot([11.85, 11.85, 1.15], [y1, 2.5, 2.5], color=INK, linewidth=0.9)
    arrow(1.15, 2.5, 1.15, y2 + h)

    # row 2: generate, check, revise
    box(0.1, y2, 2.1, h, "Writer 7B", "8 samples, T=0.8", "model")
    box(2.7, y2, 2.0, h, "Repair", "requote, fix names\nagainst schema", "code")
    box(5.2, y2, 2.2, h, "Execute + group", "by returned rows", "code")
    box(8.5, y2, 2.2, h, "Reviser 3B", "top 2 groups + rows,\n8 samples", "model")
    box(11.2, y2, 1.7, h, "Vote", "largest group", "code")
    arrow(2.2, y2 + h / 2, 2.7, y2 + h / 2)
    arrow(4.7, y2 + h / 2, 5.2, y2 + h / 2)
    arrow(7.4, y2 + h / 2, 8.5, y2 + h / 2)
    note(7.95, y2 + h / 2 + 0.1, "groups\ndisagree")
    arrow(10.7, y2 + h / 2, 11.2, y2 + h / 2)
    arrow(6.3, y2, 12.05, y2, rad=0.22)
    note(9.15, 0.12, f"all samples agree: answer after 1 model call ({unanimous:.0f}% of BIRD dev)", va="top")

    handles = [legend_dot(COLOR["accent-maroon"], "deterministic code"),
               legend_dot(OURS, "model call"), legend_dot(COLOR["accent-yellow"], "input")]
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, 1.02), ncol=3, fontsize=9.5)
    fig.savefig(out)
    plt.close(fig)
    return n, unanimous


# --- Figure 2 ----------------------------------------------------------------

def recall_by_database(out, ours="tbl8k-seed2", base="col25"):
    rows, _ = _load_recall()
    by = defaultdict(Counter)
    for r in rows:
        for key in (r["db_id"], "all 11"):
            by[key]["n"] += 1
            by[key][base] += r[base]["c_ok"]
            by[key][ours] += r[ours]["c_ok"]
    dbs = sorted((k for k in by if k != "all 11"), key=lambda d: by[d][ours] / by[d]["n"]) + ["all 11"]
    b = [100 * by[d][base] / by[d]["n"] for d in dbs]
    o = [100 * by[d][ours] / by[d]["n"] for d in dbs]

    fig, ax = plt.subplots(figsize=(13, 4.6))
    x = np.arange(len(dbs)) * 1.5
    w, pitch = 0.5, 0.62
    ax.bar(x - pitch / 2, b, w, color=NEUTRALS[1], zorder=3)
    ax.bar(x + pitch / 2, o, w, **ours_bar())
    for xi, v in zip(x - pitch / 2, b):
        ax.text(xi, v + 1.2, f"{v:.0f}", ha="center", va="bottom", fontsize=8.3, color=INK)
    for xi, v in zip(x + pitch / 2, o):
        ax.text(xi, v + 1.2, f"{v:.0f}", ha="center", va="bottom", fontsize=8.3, color=INK)
    labels = [textwrap.fill(d.replace("_", " "), 12) + f"\n(n={by[d]['n']})" for d in dbs]
    ax.set_xticks(x, labels, fontsize=8.3, rotation=0)
    ax.set_ylim(0, 115)
    ax.set_ylabel("Questions with every gold column shown (%)")
    ax.axvline(x[-1] - 0.75, color=COLOR["border"], linewidth=1)
    ax.legend(handles=[legend_dot(NEUTRALS[1], "top-25 columns + keys (previous default)"),
                       legend_dot(OURS, "table linker, 8k-token budget")],
              loc="upper left", ncol=2, fontsize=9.5)
    fig.savefig(out)
    plt.close(fig)


# --- Figure 3 ----------------------------------------------------------------

ARMS = [
    ("col25", "top-25 columns + keys (previous default)"),
    ("col100", "top-100 columns + keys"),
    ("tbl4k", "table linker, 4 seeds, 4k budget"),
    ("tbl8k-noadj", "table linker, 4 seeds, no join-following"),
    ("tbl8k-nv", "table linker, 4 seeds, no value index"),
    ("tbl8k", "table linker, 4 seed tables"),
    ("tbl8k-seed2", "table linker, default (2 seeds)"),
]


def linker_ablation(out):
    _, summary = _load_recall()
    vals = [100 * summary[k]["col_srr"] for k, _ in ARMS]
    toks = [summary[k]["tokens"] for k, _ in ARMS]
    fig, ax = plt.subplots(figsize=(9, 4.2))
    y = np.arange(len(ARMS))[::-1]
    for yi, (k, _), v in zip(y, ARMS, vals):
        kw = ours_bar() if k == "tbl8k-seed2" else {"color": NEUTRALS[0] if k.startswith("col") else NEUTRALS[1], "zorder": 3}
        ax.barh(yi, v, 0.62, **kw)
    for yi, v, t in zip(y, vals, toks):
        ax.text(v + 0.8, yi, f"{v:.1f}%  ({t:,.0f} tok)", va="center", fontsize=8.8, color=INK)
    ax.set_yticks(y, [label for _, label in ARMS], fontsize=9.5)
    ax.set_xlim(0, 100)
    ax.grid(axis="x")
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Questions with every gold column shown (%), 1,534 BIRD dev questions")
    fig.savefig(out)
    plt.close(fig)


# --- Figure 1 ----------------------------------------------------------------

def bird_by_difficulty(out):
    runs = [
        ("bird_dev__no_reviser", "no adapter (writer revises)", NEUTRALS[0]),
        ("bird_dev__reviser_bird-spider1", "reviser bird-spider1/", NEUTRALS[2]),
        ("bird_dev__reviser_bird", "reviser bird/", None),
    ]
    groups = ["simple", "moderate", "challenging", "overall"]
    fig, ax = plt.subplots(figsize=(9, 4.2))
    x = np.arange(len(groups)) * 1.6
    w, pitch = 0.36, 0.46
    for j, (run, label, color) in enumerate(runs):
        s = json.loads((RESULTS / run / "summary.json").read_text())
        d = s["by_difficulty"]
        vals = [100 * d[g]["execution_accuracy"] for g in groups[:-1]] + [100 * s["execution_accuracy"]]
        pos = x + (j - 1) * pitch
        ax.bar(pos, vals, w, **(ours_bar() if color is None else {"color": color, "zorder": 3}))
        for p, v in zip(pos, vals):
            ax.text(p, v + 0.8, f"{v:.1f}", ha="center", va="bottom", fontsize=8.3, color=INK)
    n = {g: s["by_difficulty"][g]["n"] for g in groups[:-1]}
    n["overall"] = s["n_questions"]
    ax.set_xticks(x, [f"{g}\n(n={n[g]:,})" for g in groups], fontsize=9.5)
    ax.set_ylim(0, 80)
    ax.set_ylabel("Execution accuracy (%)")
    ax.legend(handles=[legend_dot(OURS if c is None else c, lab) for _, lab, c in runs],
              loc="upper right", ncol=1, fontsize=9)
    fig.savefig(out)
    plt.close(fig)


def main():
    apply()
    n, unanimous = pipeline(HERE / "pipeline.png")
    recall_by_database(HERE / "recall_by_database.png")
    linker_ablation(HERE / "linker_ablation.png")
    bird_by_difficulty(HERE / "bird_by_difficulty.png")
    print(f"wrote 4 figures; {unanimous:.1f}% of {n} BIRD questions answered with one model call")


if __name__ == "__main__":
    main()
