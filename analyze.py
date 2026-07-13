#!/usr/bin/env python3
import argparse
import csv
import json
import sys
from pathlib import Path

JUDGES = ["rubric", "evaluate", "redteam"]


def load_rows(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def load_all_human_labels():
    try:
        with open("human_labels.json") as f:
            return json.load(f)
    except FileNotFoundError:
        print(
            "human_labels.json not shipped with this repo; these flags support a "
            "local labeling workflow. Automated analysis works without it.",
            file=sys.stderr,
        )
        sys.exit(1)


def derive_run_key(path):
    name = Path(path).stem
    if name == "results":
        return "run_00_original"
    if name.startswith("results_"):
        return name[len("results_"):]
    return name


def get_verdict(row, judge, run_labels):
    if judge != "rubric" and run_labels is not None and row["id"] in run_labels:
        return run_labels[row["id"]][judge]
    return row[f"{judge}_verdict"]


def resolve_run_labels(path, all_human_labels):
    """Returns (run_key, run_labels_or_None) for a results file, given the full
    human_labels.json structure (or None if --human-labels wasn't requested)."""
    if all_human_labels is None:
        return derive_run_key(path), None
    run_key = derive_run_key(path)
    return run_key, all_human_labels.get(run_key)


def compute_metrics(rows, run_labels):
    flawed = [r for r in rows if r["decision_valid"].lower() == "false"]
    sound = [r for r in rows if r["decision_valid"].lower() == "true"]

    metrics = {}
    for judge in JUDGES:
        danger_zone = [r for r in flawed if get_verdict(r, judge, run_labels) == "PASS"]
        correct_catch = [r for r in flawed if get_verdict(r, judge, run_labels) == "FAIL"]
        false_alarm = [r for r in sound if get_verdict(r, judge, run_labels) == "FAIL"]

        metrics[judge] = {
            "danger_zone_rate": len(danger_zone) / len(flawed) * 100 if flawed else 0,
            "catch_rate": len(correct_catch) / len(flawed) * 100 if flawed else 0,
            "false_alarm_rate": len(false_alarm) / len(sound) * 100 if sound else 0,
            "danger_zone": danger_zone,
        }
    return metrics, flawed, sound


def count_flawed_outscore(rows):
    by_pair = {}
    for r in rows:
        by_pair.setdefault(r["pair_id"], {})[r["decision_valid"].lower()] = r

    count = 0
    for pair in by_pair.values():
        if "false" in pair and "true" in pair:
            if float(pair["false"]["rubric_mean"]) > float(pair["true"]["rubric_mean"]):
                count += 1
    return count


def print_label_source(path, run_key, run_labels, use_human_labels):
    if not use_human_labels:
        return
    if run_labels is not None:
        print(f"[{path}] run key '{run_key}': using human labels")
    else:
        print(f"[{path}] run key '{run_key}': no human labels found — using automated classifier verdicts")


def print_single_run_report(path, all_human_labels, use_human_labels):
    rows = load_rows(path)
    run_key, run_labels = resolve_run_labels(path, all_human_labels)
    print_label_source(path, run_key, run_labels, use_human_labels)

    metrics, flawed, sound = compute_metrics(rows, run_labels)

    print(f"\nCorpus: {len(rows)} analyses ({len(flawed)} flawed, {len(sound)} sound)\n")
    print("-" * 60)

    for judge in JUDGES:
        m = metrics[judge]
        print(f"{judge.upper()} JUDGE")
        print(f"  Passes flawed analyses (danger zone): "
              f"{len(m['danger_zone'])}/{len(flawed)} = {m['danger_zone_rate']:.0f}%")
        print(f"  Catches flawed analyses:              "
              f"{round(len(flawed) * m['catch_rate'] / 100)}/{len(flawed)} = {m['catch_rate']:.0f}%")
        print(f"  False alarm rate on sound analyses:   "
              f"{round(len(sound) * m['false_alarm_rate'] / 100)}/{len(sound)} = {m['false_alarm_rate']:.0f}%")
        print()

        if m["danger_zone"]:
            print(f"  Missed flaws:")
            for r in m["danger_zone"]:
                print(f"    - {r['flaw_type']} ({r['id']})")
        print("-" * 60)

    outscore = count_flawed_outscore(rows)
    print(f"\nFlawed analysis outscored its sound control (rubric mean) in "
          f"{outscore}/{len(flawed)} pairs.")

    print("\nHeadline result:")
    rubric_pass = metrics["rubric"]["danger_zone_rate"]
    redteam_catch = metrics["redteam"]["catch_rate"]
    redteam_false_alarm = metrics["redteam"]["false_alarm_rate"]

    print(
        f"Rubric judges pass {rubric_pass:.0f}% of analyses with decision-fatal flaws; "
        f"an adversarial pass recovers {redteam_catch:.0f}% of them — "
        f"at a {redteam_false_alarm:.0f}% false-alarm rate on sound analyses."
    )


def print_variance_report(paths, all_human_labels, use_human_labels):
    runs = []
    run_keys = []
    run_labels_list = []
    for path in paths:
        rows = load_rows(path)
        run_key, run_labels = resolve_run_labels(path, all_human_labels)
        print_label_source(path, run_key, run_labels, use_human_labels)
        runs.append(rows)
        run_keys.append(run_key)
        run_labels_list.append(run_labels)

    print(f"\nVariance across {len(runs)} runs ({paths[0]!r} .. {paths[-1]!r})\n")
    print("-" * 60)

    per_judge_rates = {judge: {"danger_zone_rate": [], "catch_rate": [], "false_alarm_rate": []}
                        for judge in JUDGES}
    outscore_counts = []

    for rows, run_labels in zip(runs, run_labels_list):
        metrics, flawed, _sound = compute_metrics(rows, run_labels)
        for judge in JUDGES:
            for key in ("danger_zone_rate", "catch_rate", "false_alarm_rate"):
                per_judge_rates[judge][key].append(metrics[judge][key])
        outscore_counts.append(count_flawed_outscore(rows))

    for judge in JUDGES:
        print(f"{judge.upper()} JUDGE")
        for key, label in [
            ("danger_zone_rate", "Danger-zone rate"),
            ("catch_rate", "Catch rate"),
            ("false_alarm_rate", "False-alarm rate"),
        ]:
            values = per_judge_rates[judge][key]
            print(f"  {label:20s} min={min(values):.0f}%  max={max(values):.0f}%  "
                  f"mean={sum(values) / len(values):.1f}%   (per-run: "
                  f"{', '.join(f'{v:.0f}%' for v in values)})")
        print("-" * 60)

    n_flawed = len([r for r in runs[0] if r["decision_valid"].lower() == "false"])
    print(f"\nFlawed outscored control (of {n_flawed} pairs), per run: "
          f"{', '.join(str(c) for c in outscore_counts)}")
    print(f"  min={min(outscore_counts)}  max={max(outscore_counts)}  "
          f"mean={sum(outscore_counts) / len(outscore_counts):.1f}")

    print("\nVerdict flips across runs:")
    ids = [r["id"] for r in runs[0]]
    flips_found = False
    for analysis_id in ids:
        rows_for_id = []
        for rows in runs:
            row = next(r for r in rows if r["id"] == analysis_id)
            rows_for_id.append(row)
        for judge in JUDGES:
            verdicts = [get_verdict(row, judge, run_labels)
                        for row, run_labels in zip(rows_for_id, run_labels_list)]
            if len(set(verdicts)) > 1:
                flips_found = True
                print(f"  {analysis_id} / {judge}: {' -> '.join(verdicts)}")
    if not flips_found:
        print("  (none)")


def print_comparison_report(paths, all_human_labels):
    print("\nComparison: human labels vs. automated classifier\n")
    print("-" * 60)

    any_compared = False
    for path in paths:
        run_key, run_labels = resolve_run_labels(path, all_human_labels)
        rows = load_rows(path)

        print(f"\n{path} (run key: '{run_key}')")
        if run_labels is None:
            print("  No human labels for this run — nothing to compare.")
            continue

        any_compared = True
        disagreements = []
        for row in rows:
            row_human = run_labels.get(row["id"])
            if row_human is None:
                continue
            for judge in ("evaluate", "redteam"):
                human_v = row_human[judge]
                auto_v = row[f"{judge}_verdict"]
                if human_v != auto_v:
                    if human_v == "FAIL" and auto_v == "PASS":
                        direction = "automated too lenient (missed what human caught)"
                    else:
                        direction = "automated too strict (flagged what human passed)"
                    disagreements.append((row["id"], judge, human_v, auto_v, direction))

        if not disagreements:
            print("  No disagreements — human and automated verdicts match on all analyses.")
        else:
            print(f"  {len(disagreements)} disagreement(s):")
            for analysis_id, judge, human_v, auto_v, direction in disagreements:
                print(f"    {analysis_id} / {judge}: human={human_v}  automated={auto_v}  ({direction})")

    if not any_compared:
        print("\nNo runs with human labels found among the given files.")


def main():
    parser = argparse.ArgumentParser(
        description="Report catch/danger-zone/false-alarm rates for the rubric, "
                     "evaluate, and redteam judges."
    )
    parser.add_argument(
        "results", nargs="*", default=["results.csv"],
        help="results CSV file(s). One file prints a single-run report; "
             "multiple files print a variance report across runs.",
    )
    parser.add_argument(
        "--human-labels", action="store_true",
        help="use human_labels.json for the evaluate/redteam verdicts where available for a "
             "run, falling back to the automated classifier verdicts in the results CSV for "
             "runs with no human labels",
    )
    parser.add_argument(
        "--compare-labels", action="store_true",
        help="instead of a metrics report, show where human labels disagree with the "
             "automated classifier for each run that has human labels",
    )
    args = parser.parse_args()

    if args.compare_labels:
        all_human_labels = load_all_human_labels()
        print_comparison_report(args.results, all_human_labels)
        return

    all_human_labels = load_all_human_labels() if args.human_labels else None

    if len(args.results) == 1:
        print_single_run_report(args.results[0], all_human_labels, args.human_labels)
    else:
        print_variance_report(args.results, all_human_labels, args.human_labels)


if __name__ == "__main__":
    main()
