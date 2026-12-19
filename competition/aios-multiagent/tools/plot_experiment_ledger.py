"""Render the review figure from the experiment ledger without calling models."""

import argparse
from collections import Counter
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator


BASE = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, help="Path to a font with Chinese glyphs")
    args = parser.parse_args()
    if args.font:
        font_manager.fontManager.addfont(args.font)
        plt.rcParams["font.family"] = font_manager.FontProperties(fname=args.font).get_name()
    else:
        plt.rcParams["font.family"] = ["Microsoft YaHei", "Noto Sans CJK SC", "sans-serif"]
    with (BASE / "EXPERIMENT_LEDGER.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    batches = [row for row in rows if row["kind"] == "batch"]
    values = [row for row in batches if row["metric"] == "live_timing" and row["saving_pct"]]
    counts = Counter(row["status"] for row in batches)
    detail_count = sum(row["kind"] == "failure" for row in rows)
    index_count = sum(row["kind"] == "index" for row in rows)

    background = "#F6FAFA"
    ink, muted, teal, rust = "#112934", "#49636B", "#127A6B", "#A36243"
    fig = plt.figure(figsize=(12, max(6.8, 3.5 + .39 * len(values))), dpi=140, facecolor=background)
    fig.text(.045, .92, "Consilium 验证台账", fontsize=24, fontweight="bold", color=ink)
    fig.text(.046, .862, "现场性能、通过批次和无效样本保留各自的分母", fontsize=11, color=muted)
    timing = fig.add_axes((.285, .20, .38, .57), facecolor=background)
    mix = fig.add_axes((.76, .43, .20, .34), facecolor=background)
    for ax in (timing, mix):
        ax.set_axisbelow(True)
        ax.grid(axis="x", color="#DCE9E8", linewidth=.8)
        ax.tick_params(axis="both", length=0, colors=muted, labelsize=9)
        for spine in ax.spines.values():
            spine.set_visible(False)
    scores = [float(row["saving_pct"]) for row in values]
    labels = [f'{row["scenario"]} · {row["passed"]}/{row["total"]} 对' for row in values]
    y = range(len(values))
    timing.barh(y, scores, color=[teal if score >= 20 else "#A5B6BB" for score in scores], height=.53)
    timing.set_yticks(y, labels, fontsize=9)
    timing.invert_yaxis()
    timing.axvline(20, color=rust, ls="--", lw=1)
    timing.set_xlim(min(0, *scores) - .1, max(42, *scores) + 8)
    timing.set_title("有效现场配对节时（%）", loc="left", fontweight="bold", color=ink, pad=12)
    for i, score in enumerate(scores):
        timing.text(score+1, i, f"{score:.2f}%", va="center", fontsize=9, color=ink)
    groups = [("passed", "全通过", teal), ("partial", "部分通过", "#6E9CA0"),
              ("failed", "失败", "#A24C4B"), ("invalid", "无效", rust), ("recorded", "有计时", "#A5B6BB")]
    groups = [(key, label, color) for key, label, color in groups if counts[key]]
    mix.barh(range(len(groups)), [counts[key] for key, _, _ in groups], height=.53,
             color=[color for _, _, color in groups])
    mix.set_yticks(range(len(groups)), [label for _, label, _ in groups])
    mix.xaxis.set_major_locator(MaxNLocator(integer=True))
    mix.set_xlim(0, max(1, *counts.values())+3)
    mix.invert_yaxis()
    mix.set_title("量化条目状态", loc="left", fontweight="bold", color=ink, pad=12)
    for i, (key, _, _) in enumerate(groups):
        mix.text(counts[key]+.25, i, str(counts[key]), va="center", fontsize=9, color=ink)
    fig.text(.705, .315, f"另有 {detail_count} 条失败明细\n和 {index_count} 条历史索引",
             color=muted, fontsize=11, linespacing=1.6)
    fig.text(.045, .068, "虚线为 20% 目标。无效配对保留在台账中，计时图只采用有效配对的统计。",
             fontsize=9.5, color=muted)
    fig.savefig(BASE / "docs" / "readme" / "experiment-ledger.png", facecolor=background)
    plt.close(fig)


if __name__ == "__main__":
    main()
