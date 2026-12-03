"""README figures, drawn from the result files in results/.

    uv run --with matplotlib python assets/make_figures.py   # writes the PNGs next to this file

  pipeline.png             the pipeline, with how BIRD dev's questions split across its branches
  linker_walkthrough.png   the table linker's decisions on one 445-table question (a success)
  revision_example.png     sampling, grouping and revision on one BIRD dev question
  bird_by_difficulty.png   BIRD dev execution accuracy by difficulty, per writer setting
  recall_by_database.png   schema-linking recall per database, 445-table stress test
  linker_ablation.png      recall of each linker configuration, same test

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
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"
sys.path.insert(0, str(HERE / "brand"))
from brand_colors import COLOR, NEUTRALS, OURS, apply, legend_dot, ours_bar  # noqa: E402

INK = COLOR["foreground"]
MUTED = COLOR["muted"]
MONO = "DejaVu Sans Mono"


def _json(path):
    return json.loads((RESULTS / path).read_text())


def _box(ax, x, y, w, h, fill, edge=INK, lw=0.8, dashed=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="square,pad=0", facecolor=fill, edgecolor=edge,
                                linewidth=lw, linestyle="--" if dashed else "-"))


def _arrow(ax, x0, y0, x1, y1, rad=0.0, color=INK):
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle="-|>", mutation_scale=11, color=color,
                                 linewidth=0.9, connectionstyle=f"arc3,rad={rad}"))


# --- pipeline ------------------------------------------------------------------

def pipeline(out):
    stages = _json("bird_dev__arctic/stage_counts.json")
    n = stages["n_questions"]
    c = stages["stage_counts"]
    unanimous, changed, kept, none = (c["unanimous"], c["revised:changed_answer"],
                                      c["revised:kept_top1"], c["no_executable_candidate"])
    revised = changed + kept

    fig, ax = plt.subplots(figsize=(13, 6.4))
    ax.set_xlim(0, 13)
    ax.set_ylim(-0.75, 5.75)
    ax.axis("off")
    kinds = {"code": (COLOR["accent-maroon"], COLOR["background"]),
             "model": (OURS, INK), "data": (COLOR["accent-yellow"], INK)}

    def box(x, y, w, h, title, sub, kind):
        fill, text = kinds[kind]
        _box(ax, x, y, w, h, fill)
        ax.text(x + w / 2, y + h * 0.7, title, ha="center", va="center", fontsize=10.5, color=text)
        ax.text(x + w / 2, y + h * 0.32, sub, ha="center", va="center", fontsize=8.1, color=text, linespacing=1.35)

    def note(x, y, text, va="bottom", ha="center", color=MUTED):
        ax.text(x, y, text, ha=ha, va=va, fontsize=8.3, color=color, linespacing=1.35)

    h = 1.2
    y1 = 3.15
    box(0.1, y1, 1.8, h, "Question", "+ evidence\n+ database id", "data")
    box(2.4, y1, 2.2, h, "Introspect", "tables, types, keys, FKs,\n3 distinct values / column", "code")
    box(5.1, y1, 2.0, h, "Measure", "render full DDL,\ncount tokens", "code")
    box(7.7, y1, 2.5, h, "Table linker", "score tables, 2 seeds,\nfollow FKs, fill budget", "code")
    box(10.8, y1, 2.1, h, "DDL prompt", "CREATE TABLE\n+ column comments", "code")
    _arrow(ax, 1.9, y1 + h / 2, 2.4, y1 + h / 2)
    _arrow(ax, 4.6, y1 + h / 2, 5.1, y1 + h / 2)
    _arrow(ax, 7.1, y1 + h / 2, 7.7, y1 + h / 2)
    note(7.4, y1 + h / 2 + 0.08, "> 10k")
    _arrow(ax, 10.2, y1 + h / 2, 10.8, y1 + h / 2)
    _arrow(ax, 6.1, y1 + h, 11.85, y1 + h, rad=-0.2)
    note(8.95, y1 + h + 0.66, "≤ 10k tokens: whole schema (every BIRD, Spider 1.0 and Spider 2.0-Lite database)")

    y2 = 0.85
    ax.plot([11.85, 11.85, 1.15], [y1, 2.55, 2.55], color=INK, linewidth=0.9)
    _arrow(ax, 1.15, 2.55, 1.15, y2 + h)

    box(0.1, y2, 2.1, h, "Writer 7B", "8 samples, T = 0.8\n≤ 1,536 tokens each", "model")
    box(2.7, y2, 2.0, h, "Repair", "requote names,\nfix unknown names", "code")
    box(5.2, y2, 2.2, h, "Execute + group", "same rows\n= same group", "code")
    box(8.5, y2, 2.2, h, "Reviser 3B", "2 largest groups,\n≤ 5 rows each, 8 samples", "model")
    box(11.2, y2, 1.7, h, "Vote", "largest group\nof revisions", "code")
    _arrow(ax, 2.2, y2 + h / 2, 2.7, y2 + h / 2)
    _arrow(ax, 4.7, y2 + h / 2, 5.2, y2 + h / 2)
    _arrow(ax, 7.4, y2 + h / 2, 8.5, y2 + h / 2)
    note(7.95, y2 + h / 2 + 0.1, f"disagree\n{revised:,} ({100 * revised / n:.0f}%)")
    _arrow(ax, 10.7, y2 + h / 2, 11.2, y2 + h / 2)
    note(9.6, y2 - 0.08, f"changed the answer: {changed}\nkept the leader: {kept}", va="top")
    _arrow(ax, 5.6, y2, 12.05, y2, rad=0.3)
    note(6.3, -0.5, f"all samples agree: {unanimous:,} ({100 * unanimous / n:.1f}%), answered after 1 model call",
         va="center", ha="left")
    note(5.2, y2 - 0.08, f"nothing executes:\n{none} ({100 * none / n:.0f}%), first\nsample returned",
         va="top", ha="right")

    handles = [legend_dot(COLOR["accent-maroon"], "deterministic code"), legend_dot(OURS, "model call"),
               legend_dot(COLOR["accent-yellow"], "input")]
    ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.0, 1.0), ncol=3, fontsize=9.5)
    note(13.0, 5.62, f"counts: BIRD dev, {n:,} questions, writer Arctic-Text2SQL-R1-7B, reviser bird/",
         va="top", ha="right")
    fig.savefig(out)
    plt.close(fig)


# --- linker walk-through ------------------------------------------------------

def linker_trace(trace_file, out, n_steps=14):
    d = _json(trace_file)
    steps = d["steps"][:n_steps]
    gold = set(d["gold_tables"])
    budget = d["budget"]
    comps = [("retrieval", "column similarity", NEUTRALS[1]),
             ("value", "cell-value match", COLOR["accent-yellow"]),
             ("name", "table name in question", NEUTRALS[0]),
             ("join", "FK neighbour of a selected table (+0.5)", OURS)]

    fig, ax = plt.subplots(figsize=(13, 0.44 * len(steps) + 1.9))
    y = np.arange(len(steps))[::-1]
    used = 0
    for yi, s in zip(y, steps):
        t = s["table"]
        sc = d["scores"].get(t, {})
        vals = {"retrieval": sc.get("retrieval", 0.0), "value": sc.get("value", 0.0), "name": sc.get("name", 0.0),
                "join": 0.5 if s["via"] == "join" else 0.0}
        left = 0.0
        alpha = 1.0 if s["accepted"] else 0.3
        for key, _, color in comps:
            v = vals[key]
            if v <= 0:
                continue
            kw = {"color": color, "alpha": alpha, "zorder": 3}
            if key == "join":
                kw = {**ours_bar(), "alpha": alpha}
            ax.barh(yi, v, 0.62, left=left, **kw)
            left += v
        if s["accepted"]:
            used += s["cost"]
            status = f"added   {s['cost']:>5,} tok   total {used:>5,} / {budget:,}"
        else:
            status = f"skipped {s['cost']:>5,} tok   over budget"
        extra = f"   + bridge {', '.join(s['bridges'])}" if s["bridges"] else ""
        ax.text(left + 0.04, yi, status + extra, va="center", fontsize=8.3, family=MONO,
                color=INK if s["accepted"] else MUTED)
    labels = []
    for i, s in enumerate(steps, 1):
        t = s["table"]
        mark = " *gold*" if t.lower() in gold else ""
        labels.append(f"{i:>2}  {s['phase']:<6}  {t}  [{d['source_db'][t]}]{mark}")
    ax.set_yticks(y, labels, fontsize=8.8, family=MONO)
    for tick, s in zip(ax.get_yticklabels(), steps):
        if d["source_db"][s["table"]] == d["db_id"]:
            tick.set_color(COLOR["link"])  # tables of the real database
    ax.set_xlim(0, 4.6)
    ax.set_xticks([0, 0.5, 1.0, 1.5, 2.0, 2.5])
    ax.grid(axis="x")
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("priority when considered")
    ax.legend(handles=[legend_dot(col, lab) for _, lab, col in comps], loc="lower center",
              bbox_to_anchor=(0.45, 1.0), ncol=4, fontsize=9)
    fig.savefig(out)
    plt.close(fig)


# --- revision example ---------------------------------------------------------

def revision_example(out):
    d = _json("revision_example_537.json")
    groups = d["groups"]
    trace = d["stage_trace"]
    agree = next(t for t in trace if t.startswith("csc:revised")).split(":")[2]  # e.g. "6/8"
    k, total = (int(x) for x in agree.split("/"))
    gcol = [NEUTRALS[1], COLOR["accent-yellow"]]

    fig, ax = plt.subplots(figsize=(13, 4.9))
    ax.set_xlim(0, 13)
    ax.set_ylim(0, 4.9)
    ax.axis("off")

    q = textwrap.fill(d["question"], 21)
    ev = textwrap.fill("Hint: " + d["evidence"], 26)
    _box(ax, 0.1, 1.2, 2.3, 2.6, COLOR["card"], edge=COLOR["border"])
    ax.text(0.25, 3.65, f"BIRD dev #{d['qid']}", fontsize=8.3, color=MUTED, va="top")
    ax.text(0.25, 3.3, q, fontsize=9.4, color=INK, va="top", linespacing=1.35)
    ax.text(0.25, 2.0, ev, fontsize=8.1, color=MUTED, va="top", linespacing=1.3)

    def rows_text(rows):
        return ", ".join(str(tuple(r)) for r in rows)

    ax.text(3.05, 4.45, "writer: 8 samples,\ngrouped by result", fontsize=9.2, color=INK, ha="center",
            linespacing=1.3)
    _arrow(ax, 2.4, 2.5, 2.62, 2.5)
    ys = [2.35, 0.25]
    for gi, (g, y0) in enumerate(zip(groups, ys)):
        for j, sid in enumerate(g["sample_ids"]):
            col, row = j % 2, j // 2
            _box(ax, 2.72 + col * 0.36, y0 + 1.0 - row * 0.4, 0.28, 0.28, gcol[gi], lw=0.5)
            ax.text(2.86 + col * 0.36, y0 + 1.14 - row * 0.4, str(sid + 1), fontsize=7, color=INK,
                    ha="center", va="center")
        _box(ax, 3.6, y0, 4.3, 1.75, COLOR["background"], edge=gcol[gi], lw=1.6)
        ax.text(3.75, y0 + 1.6, f"group {gi + 1}: {len(g['sample_ids'])} votes", fontsize=9.2, color=INK, va="top")
        sql = "\n".join(line.strip() for line in g["sql"].strip().splitlines())
        ax.text(3.75, y0 + 1.25, sql, fontsize=7.8, family=MONO, color=INK, va="top", linespacing=1.3)
        ax.text(7.75, y0 + 0.12, f"returns {rows_text(g['rows'])}", fontsize=8.6, family=MONO,
                color=COLOR["link"], ha="right", va="bottom")
        _arrow(ax, 7.9, y0 + 0.87, 8.5, 2.2 + (0.35 if gi == 0 else -0.35))

    _box(ax, 8.5, 1.55, 1.8, 1.3, OURS)
    ax.text(9.4, 2.45, "Reviser 3B", fontsize=10.5, color=INK, ha="center")
    ax.text(9.4, 1.95, "sees both queries\n+ their rows", fontsize=8.1, color=INK, ha="center", va="center")
    _arrow(ax, 10.3, 2.2, 10.75, 2.2)

    ax.text(11.75, 3.45, "8 revisions", fontsize=9.5, color=INK, ha="center")
    for i in range(total):
        col, row = i % 4, i // 4
        fill = gcol[1] if i < k else COLOR["card"]
        _box(ax, 11.1 + col * 0.34, 2.85 - row * 0.4, 0.26, 0.26, fill, lw=0.5)
    ax.text(11.75, 1.95, f"{k} return {rows_text(d['final_rows'])}\n{total - k} other", fontsize=8.6,
            family=MONO, color=INK, ha="center", va="top", linespacing=1.4)
    ax.text(11.75, 1.15, f"answer: {rows_text(d['final_rows'])}\ngold:   {rows_text(d['gold_rows'])}",
            fontsize=8.6, family=MONO, color=COLOR["link"], ha="center", va="top", linespacing=1.4)
    ax.text(11.75, 0.3, "4-4 tie: group 1 led by\nsample order (wrong)", fontsize=8.1,
            color=MUTED, ha="center", va="top", linespacing=1.35)
    fig.savefig(out)
    plt.close(fig)


# --- results charts -----------------------------------------------------------

def bird_by_difficulty(out):
    runs = [("bird_dev__reviser_bird", "Qwen2.5-Coder-7B AWQ writer", NEUTRALS[0]),
            ("bird_dev__arctic_4096", "Arctic writer, 4,096 tokens", NEUTRALS[2]),
            ("bird_dev__arctic", "Arctic writer, 1,536 tokens", None)]
    groups = ["simple", "moderate", "challenging", "overall"]
    fig, ax = plt.subplots(figsize=(9, 4.2))
    x = np.arange(len(groups)) * 1.6
    w, pitch = 0.36, 0.46
    for j, (run, _, color) in enumerate(runs):
        s = _json(f"{run}/summary.json")
        dd = s["by_difficulty"]
        vals = [100 * dd[g]["execution_accuracy"] for g in groups[:-1]] + [100 * s["execution_accuracy"]]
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
              loc="upper right", fontsize=9)
    fig.savefig(out)
    plt.close(fig)


def recall_by_database(out, ours="tbl8k-seed2", base="col25"):
    rows = [json.loads(line) for line in (RESULTS / "linker_recall_mega/per_question.jsonl").read_text().splitlines()]
    by = defaultdict(Counter)
    for r in rows:
        for key in (r["db_id"], "all 11"):
            by[key]["n"] += 1
            by[key][base] += r[base]["c_ok"]
            by[key][ours] += r[ours]["c_ok"]
    dbs = sorted((k for k in by if k != "all 11"), key=lambda db: by[db][ours] / by[db]["n"]) + ["all 11"]
    b = [100 * by[db][base] / by[db]["n"] for db in dbs]
    o = [100 * by[db][ours] / by[db]["n"] for db in dbs]
    fig, ax = plt.subplots(figsize=(13, 4.6))
    x = np.arange(len(dbs)) * 1.5
    w, pitch = 0.5, 0.62
    ax.bar(x - pitch / 2, b, w, color=NEUTRALS[1], zorder=3)
    ax.bar(x + pitch / 2, o, w, **ours_bar())
    for xs, vs in ((x - pitch / 2, b), (x + pitch / 2, o)):
        for xi, v in zip(xs, vs):
            ax.text(xi, v + 1.2, f"{v:.0f}", ha="center", va="bottom", fontsize=8.3, color=INK)
    ax.set_xticks(x, [textwrap.fill(db.replace("_", " "), 12) + f"\n(n={by[db]['n']})" for db in dbs], fontsize=8.3)
    ax.set_ylim(0, 115)
    ax.set_ylabel("Questions with every gold column shown (%)")
    ax.axvline(x[-1] - 0.75, color=COLOR["border"], linewidth=1)
    ax.legend(handles=[legend_dot(NEUTRALS[1], "top-25 columns + keys (previous default)"),
                       legend_dot(OURS, "table linker, 8k-token budget")], loc="upper left", ncol=2, fontsize=9.5)
    fig.savefig(out)
    plt.close(fig)


ARMS = [("col25", "top-25 columns + keys (previous default)"),
        ("col100", "top-100 columns + keys"),
        ("tbl4k", "table linker, 4 seeds, 4k-token budget"),
        ("tbl8k-noadj", "table linker, 4 seeds, no join-following"),
        ("tbl8k-nv", "table linker, 4 seeds, no value index"),
        ("tbl8k", "table linker, 4 seed tables"),
        ("tbl8k-seed2", "table linker, default (2 seeds)")]
DEFAULT_ARM = "tbl8k-seed2"


def linker_ablation(out):
    summary = _json("linker_recall_mega/summary.json")
    fig, ax = plt.subplots(figsize=(9, 4.6))
    y = np.arange(len(ARMS))[::-1]
    for yi, (key, _) in zip(y, ARMS):
        v = 100 * summary[key]["col_srr"]
        kw = ours_bar() if key == DEFAULT_ARM else {"color": NEUTRALS[0] if key.startswith("col") else NEUTRALS[1],
                                                       "zorder": 3}
        ax.barh(yi, v, 0.62, **kw)
        ax.text(v + 0.8, yi, f"{v:.1f}%  ({summary[key]['tokens']:,.0f} tok)", va="center", fontsize=8.8, color=INK)
    ax.set_yticks(y, [label for _, label in ARMS], fontsize=9.5)
    ax.set_xlim(0, 100)
    ax.grid(axis="x")
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Questions with every gold column shown (%), 1,534 BIRD dev questions")
    fig.savefig(out)
    plt.close(fig)


def main():
    apply()
    pipeline(HERE / "pipeline.png")
    linker_trace("linker_trace_1040.json", HERE / "linker_walkthrough.png")
    revision_example(HERE / "revision_example.png")
    bird_by_difficulty(HERE / "bird_by_difficulty.png")
    recall_by_database(HERE / "recall_by_database.png")
    linker_ablation(HERE / "linker_ablation.png")
    print("wrote 6 figures")


if __name__ == "__main__":
    main()
