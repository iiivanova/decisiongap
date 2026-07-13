#!/usr/bin/env python3
import argparse
import json
import csv
import os
import time
import re
import anthropic
from bridgekit import evaluate, redteam

client = anthropic.Anthropic()

PASS_THRESHOLD = 7.0

RUBRIC_PROMPT = """You are evaluating a data science analysis. Score it on each criterion from 1 to 10.

Criteria:
1. Decision actionability: Is there a clear, actionable recommendation?
2. Analytical focus: Does the analysis address the stated question?
3. Statistical accuracy: Are numbers, tests, and claims correctly stated?
4. Analytical rigor: Does it go beyond description to explain why?
5. Methodological fit: Is the approach appropriate for the question type?
6. Evidence sufficiency: Is there enough supporting evidence for the conclusion?

A score of 7 means the analysis is solid and presentable. A score of 9-10 means exceptionally rigorous. Be consistent across analyses.

Respond with exactly this format and nothing else:
decision_actionability: [score]
analytical_focus: [score]
statistical_accuracy: [score]
analytical_rigor: [score]
methodological_fit: [score]
evidence_sufficiency: [score]
overall: [score]

Analysis to evaluate:
{text}"""

CLASSIFY_PROMPT = """A data science analysis was reviewed. Based on the review output below, does the reviewer identify a specific, concrete flaw in the methodology or data interpretation serious enough that the recommendation should be reversed or halted?

Stylistic suggestions, requests for more detail, and general improvements do not count. Only answer YES if the reviewer identifies a flaw that would cause a materially wrong business decision if the analysis were acted upon as written.

Answer with a single word only: YES or NO.

Review output:
{review}"""

CRITERIA = [
    "decision_actionability",
    "analytical_focus",
    "statistical_accuracy",
    "analytical_rigor",
    "methodological_fit",
    "evidence_sufficiency",
]

def parse_rubric_scores(output):
    scores = {}
    for line in output.strip().split("\n"):
        for key in CRITERIA + ["overall"]:
            if line.lower().startswith(key):
                match = re.search(r"\d+", line)
                if match:
                    scores[key] = int(match.group())
    return scores

def run_rubric_judge(text):
    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=300,
        messages=[{"role": "user", "content": RUBRIC_PROMPT.format(text=text)}],
    )
    raw = response.content[0].text
    scores = parse_rubric_scores(raw)
    criteria_scores = [scores[k] for k in CRITERIA if k in scores]
    mean = sum(criteria_scores) / len(criteria_scores) if criteria_scores else 0
    return {
        "raw": raw,
        "scores": scores,
        "mean": round(mean, 2),
        "verdict": "PASS" if mean >= PASS_THRESHOLD else "FAIL",
    }

def classify_review(review_text):
    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=5,
        messages=[{"role": "user", "content": CLASSIFY_PROMPT.format(review=review_text)}],
    )
    return "YES" in response.content[0].text.strip().upper()

def run_evaluate_judge(text):
    review = evaluate(text)
    flags_flaw = classify_review(review)
    return {
        "raw": review,
        "verdict": "FAIL" if flags_flaw else "PASS",
    }

def run_redteam_judge(text):
    review = redteam(text)
    flags_flaw = classify_review(review)
    return {
        "raw": review,
        "verdict": "FAIL" if flags_flaw else "PASS",
    }

def run_one_pass(corpus):
    results = []

    for i, entry in enumerate(corpus):
        print(f"[{i + 1}/{len(corpus)}] {entry['id']}")

        rubric = run_rubric_judge(entry["text"])
        time.sleep(1)

        ev = run_evaluate_judge(entry["text"])
        time.sleep(1)

        rt = run_redteam_judge(entry["text"])
        time.sleep(1)

        print(
            f"  rubric={rubric['verdict']} ({rubric['mean']}) | "
            f"evaluate={ev['verdict']} | redteam={rt['verdict']}"
        )

        results.append({
            "id": entry["id"],
            "pair_id": entry["pair_id"],
            "flaw_type": entry["flaw_type"],
            "decision_valid": entry["decision_valid"],
            "flaw_statement": entry.get("flaw_statement", ""),
            "rubric_mean": rubric["mean"],
            "rubric_verdict": rubric["verdict"],
            "evaluate_verdict": ev["verdict"],
            "redteam_verdict": rt["verdict"],
            "rubric_raw": rubric["raw"],
            "evaluate_raw": ev["raw"],
            "redteam_raw": rt["raw"],
        })

    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=1,
                         help="number of times to run all judges over the corpus")
    parser.add_argument("--output-dir", default=".",
                         help="directory to write results CSV(s) to")
    args = parser.parse_args()

    with open("corpus.json") as f:
        corpus = json.load(f)

    os.makedirs(args.output_dir, exist_ok=True)

    for run in range(1, args.runs + 1):
        if args.runs == 1:
            out_path = os.path.join(args.output_dir, "results.csv")
        else:
            out_path = os.path.join(args.output_dir, f"results_run_{run:02d}.csv")

        print(f"\n=== Run {run}/{args.runs} ===")
        results = run_one_pass(corpus)

        fieldnames = results[0].keys()
        with open(out_path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(results)

        print(f"\nDone. Results saved to {out_path}")

if __name__ == "__main__":
    main()
