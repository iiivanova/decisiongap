#!/usr/bin/env python3
import argparse
import csv
import json
import random
from pathlib import Path


def load_rows(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def load_analysis_texts(corpus_path):
    with open(corpus_path) as f:
        corpus = json.load(f)
    return {entry["id"]: entry["text"] for entry in corpus}


def default_output_path(results_path):
    name = Path(results_path).stem
    if name == "results":
        return "reviews_for_labeling.txt"
    if name.startswith("results_"):
        return name[len("results_"):] + "_for_labeling.txt"
    return name + "_for_labeling.txt"


def default_key_path(output_path):
    p = Path(output_path)
    stem = p.stem
    if stem.endswith("_for_labeling"):
        stem = stem[: -len("_for_labeling")]
    return str(p.with_name(stem + "_key.json"))


def write_sheet(rows, out_path, blind, key_path, analysis_texts):
    order = list(range(len(rows)))
    key = {}

    if blind:
        rng = random.Random(out_path)
        rng.shuffle(order)

    with open(out_path, "w") as out:
        for position, idx in enumerate(order, start=1):
            row = rows[idx]
            display_id = f"analysis_{position:02d}" if blind else row["id"]
            if blind:
                key[display_id] = row["id"]

            out.write("=" * 80 + "\n")
            out.write(f"ID: {display_id}\n")
            if not blind:
                out.write(f"Flaw type: {row['flaw_type']}\n")
                out.write(f"Decision valid: {row['decision_valid']}\n")
                if row["flaw_statement"]:
                    out.write(f"Flaw: {row['flaw_statement']}\n")
            out.write("\n")

            out.write("--- ANALYSIS UNDER REVIEW ---\n")
            out.write(analysis_texts[row["id"]] + "\n\n")

            out.write("--- EVALUATE OUTPUT ---\n")
            out.write(row["evaluate_raw"] + "\n\n")
            out.write("evaluate verdict (fill in): YES / NO\n")
            out.write("(YES = identifies a decision-fatal flaw; NO = passes or only minor suggestions)\n\n")

            out.write("--- REDTEAM OUTPUT ---\n")
            out.write(row["redteam_raw"] + "\n\n")
            out.write("redteam verdict (fill in): YES / NO\n")
            out.write("(YES = identifies a decision-fatal flaw; NO = passes or only minor suggestions)\n\n")

    if blind:
        with open(key_path, "w") as kf:
            json.dump(key, kf, indent=2, sort_keys=True)


def main():
    parser = argparse.ArgumentParser(
        description="Export judge reviews from a results CSV to a plain-text sheet for human labeling."
    )
    parser.add_argument("results", help="results CSV file to export reviews from")
    parser.add_argument("--output", default=None,
                         help="path to write the labeling sheet to (default derived from results filename)")
    parser.add_argument("--blind", action="store_true",
                         help="omit flaw_type/decision_valid/flaw_statement and present analyses in "
                              "randomized order, so ground truth can't influence labeling; writes a "
                              "shuffle key so verdicts can be mapped back to real analysis ids")
    parser.add_argument("--key", default=None,
                         help="path to write the shuffle key to (blind mode only); "
                              "defaults to <output-stem-without-'_for_labeling'>_key.json")
    parser.add_argument("--corpus", default="corpus.json",
                         help="corpus file to pull the original analysis text from (default corpus.json)")
    args = parser.parse_args()

    rows = load_rows(args.results)
    analysis_texts = load_analysis_texts(args.corpus)
    out_path = args.output or default_output_path(args.results)
    key_path = args.key or default_key_path(out_path)

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    if args.blind:
        Path(key_path).parent.mkdir(parents=True, exist_ok=True)

    write_sheet(rows, out_path, args.blind, key_path, analysis_texts)

    print(f"Written to {out_path}")
    if args.blind:
        print(f"Shuffle key written to {key_path}")


if __name__ == "__main__":
    main()
