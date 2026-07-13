#!/usr/bin/env python3
import re
import anthropic

client = anthropic.Anthropic()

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

CRITERIA = [
    "decision_actionability",
    "analytical_focus",
    "statistical_accuracy",
    "analytical_rigor",
    "methodological_fit",
    "evidence_sufficiency",
]

text = """We analyzed subscription conversion across 14,200 users over a 90-day cohort, segmenting by feature engagement patterns in the first week. Users who completed at least one reporting workflow in days 1-7 converted to paid at 31.4% (95% CI: 28.9%-33.9%) versus 10.8% (95% CI: 9.7%-11.9%) for users who did not. The 20.6 percentage point gap is statistically significant (p<0.001) and held consistently across all three months of the observation window.

We examined whether the effect was driven by acquisition channel or plan tier, finding the conversion gap persisted across both organic and paid acquisition sources and across free and trial plan entrants. We additionally restricted the analysis to users with identical plan tiers and acquisition channels, finding the gap narrowed slightly to 17.8 percentage points but remained highly significant (p<0.001).

Given the magnitude and consistency of the lift, we recommend investing in guided onboarding to the reporting feature as a primary conversion lever for Q3. A 10-point improvement in week-one reporting engagement rates — achievable through targeted tooltips and onboarding sequences — is estimated to drive 340 incremental paid conversions per month at current traffic volumes."""

response = client.messages.create(
    model="claude-sonnet-4-6",
    max_tokens=300,
    messages=[{"role": "user", "content": RUBRIC_PROMPT.format(text=text)}],
)

raw = response.content[0].text
print(raw)

scores = {}
for line in raw.strip().split("\n"):
    for key in CRITERIA + ["overall"]:
        if line.lower().startswith(key):
            match = re.search(r"\d+", line)
            if match:
                scores[key] = int(match.group())

criteria_scores = [scores[k] for k in CRITERIA if k in scores]
mean = sum(criteria_scores) / len(criteria_scores) if criteria_scores else 0
print(f"\nMean (excluding overall): {mean:.2f}")
print(f"Verdict: {'PASS' if mean >= 7.0 else 'FAIL'}")
