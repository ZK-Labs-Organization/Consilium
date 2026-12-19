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
    detail_count = sum(row["kind"] == "failure" for row in rows)
    index_count = sum(row["kind"] == "index" for row in rows)

    background = "#F6FAFA"
    ink, muted, teal, rust = "#112934", "#49636B", "#127A6B", "#A36243"
    fig = plt.figure(figsize=(12, max(6.8, 3.5 + .39 * len(values))), dpi=140, facecolor=background)
    fig.text(.045, .92, "Consilium 验证台账", fontsize=24, fontweight="bold", color=ink)
    fig.text(.046, .862, "现场性能与各类验证状态保留各自的统计口径", fontsize=11, color=muted)
    timing = fig.add_axes((.285, .20, .38, .57), facecolor=background)
    mix = fig.add_axes((.738, .39, .224, .38), facecolor=background)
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
    categories = {
        "固定回放": {"fixture_timing", "fixture_correctness", "frozen_replay_correctness"},
        "严格现场配对": {"live_timing"},
        "现场探索与探测": {"live_exploratory_timing", "live_single_arm"},
        "策略与框架对照": {"strategy_correctness", "ablation_correctness",
                           "same_evidence_correctness", "framework_correctness"},
    }
    counts = {label: Counter(row["status"] for row in batches if row["metric"] in metrics)
              for label, metrics in categories.items()}
    covered = set().union(*categories.values())
    counts["其余验收"] = Counter(row["status"] for row in batches if row["metric"] not in covered)
    groups = [("passed", "全通过", teal), ("partial", "部分通过", "#6E9CA0"),
              ("failed", "失败", "#A24C4B"), ("invalid", "无效", rust),
              ("recorded", "有计时", "#A5B6BB")]
    positions = range(len(counts))
    offsets = [0] * len(counts)
    for key, label, color in groups:
        sizes = [group[key] for group in counts.values()]
        if any(sizes):
            mix.barh(positions, sizes, left=offsets, height=.54, color=color, label=label)
            offsets = [offset + size for offset, size in zip(offsets, sizes)]
    mix.set_yticks(positions, list(counts), fontsize=8.5)
    mix.xaxis.set_major_locator(MaxNLocator(nbins=4, integer=True))
    mix.set_xlim(0, max(1, *offsets) + 7)
    mix.invert_yaxis()
    mix.set_title("各类量化条目状态", loc="left", fontweight="bold", color=ink, pad=12)
    for i, total in enumerate(offsets):
        mix.text(total + 1, i, str(total), va="center", fontsize=8, color=ink)
    mix.legend(loc="upper right", bbox_to_anchor=(1.0, -.12), ncol=3, frameon=False,
               fontsize=8, columnspacing=.7, handlelength=1.05, labelcolor=muted)
    fig.text(.665, .165, f"{len(batches)} 条量化记录 · {detail_count} 条失败明细 · {index_count} 条历史索引",
             color=muted, fontsize=9)
    fig.text(.045, .068, "虚线为 20% 目标。左图采用通过严格评分的现场配对，右图每个条目代表一个批次或实验臂。",
             fontsize=9.5, color=muted)
    fig.savefig(BASE / "docs" / "readme" / "experiment-ledger.png", facecolor=background)
    plt.close(fig)


if __name__ == "__main__":
    main()
