from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.reviewer import review_diff_sync


def run_benchmark(dataset_path: Path) -> dict:
    cases = json.loads(dataset_path.read_text(encoding="utf-8"))

    tp = 0
    fp = 0
    fn = 0
    clean_total = 0
    clean_false_alarms = 0
    latencies_ms = []
    per_case_results = []

    for case in cases:
        t0 = time.perf_counter()
        result = review_diff_sync(case["diff"], generate_tests=False)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(elapsed_ms)

        expected = {(item["file"], item["rule_id"]) for item in case["expected_findings"]}
        predicted = {(f.file, f.rule_id) for f in result.findings}

        case_tp = len(expected & predicted)
        case_fp = len(predicted - expected)
        case_fn = len(expected - predicted)

        tp += case_tp
        fp += case_fp
        fn += case_fn

        if case.get("is_clean", False):
            clean_total += 1
            if case_fp > 0:
                clean_false_alarms += 1

        per_case_results.append(
            {
                "id": case["id"],
                "expected": sorted(list(expected)),
                "predicted": sorted(list(predicted)),
                "tp": case_tp,
                "fp": case_fp,
                "fn": case_fn,
                "latency_ms": round(elapsed_ms, 2),
            }
        )

    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) else 0.0
    fpr_on_clean = clean_false_alarms / clean_total if clean_total else 0.0
    median_ms = statistics.median(latencies_ms) if latencies_ms else 0.0

    return {
        "total_cases": len(cases),
        "buggy_cases": len(cases) - clean_total,
        "clean_cases": clean_total,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "false_positive_rate_clean_prs": round(fpr_on_clean, 4),
        "median_latency_ms": round(median_ms, 2),
        "cases": per_case_results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate PR reviewer precision, recall, and FPR.")
    parser.add_argument("--dataset", default=str(ROOT / "eval" / "benchmark_dataset.json"))
    parser.add_argument("--min-precision", type=float, default=0.90)
    parser.add_argument("--min-recall", type=float, default=0.90)
    parser.add_argument("--max-fpr", type=float, default=0.10)
    parser.add_argument("--json", action="store_true", help="Print JSON summary")
    args = parser.parse_args()

    report = run_benchmark(Path(args.dataset))

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("| Metric | Measured Result |")
        print("|---|---|")
        print(f"| Documented PR Diffs | {report['total_cases']} ({report['buggy_cases']} defective, {report['clean_cases']} clean near-misses) |")
        print(f"| True Positives / False Positives / False Negatives | {report['tp']} / {report['fp']} / {report['fn']} |")
        print(f"| Precision | {report['precision'] * 100:.1f}% |")
        print(f"| Recall | {report['recall'] * 100:.1f}% |")
        print(f"| F1 Score | {report['f1'] * 100:.1f}% |")
        print(f"| False Positive Rate (Clean PRs) | {report['false_positive_rate_clean_prs'] * 100:.1f}% |")
        print(f"| Median Analysis Latency | {report['median_latency_ms']:.2f} ms |")

    failed = (
        report["precision"] < args.min_precision
        or report["recall"] < args.min_recall
        or report["false_positive_rate_clean_prs"] > args.max_fpr
    )
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
