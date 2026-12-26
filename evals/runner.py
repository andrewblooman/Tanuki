"""Run with python -m evals.runner [--live] [--prices INPUT OUTPUT]."""
import argparse
import hashlib
import json
import math
import os
from collections import Counter

import review
from evals.cases import cases


def score(rows, expected):
    counts = Counter(fp=len(rows))
    if not expected:
        counts.update(clean=1, noisy=int(bool(rows)))
        return counts
    skill, rule, severity, path, line, fix = expected
    candidates = [r for r in rows if (r["skill"], r["rule"], r["path"]) == (skill, rule, path)]
    if not candidates:
        counts.update(fn=1)
        return counts
    # Credit at most one prediction, preferring a correctly placed match.
    def placed(row):
        return row["anchored"] and row["line"] <= line <= row["end_line"]

    row = max(candidates, key=placed)
    counts.update(tp=1, fp=-1, placed=int(placed(row)),
                  severity=int(review.LEVELS[row["rank"]] == severity))
    if fix is not None and review.suggestion_block(row):
        counts.update(suggested=1, exact=int(row["line"] == row["end_line"] == line
                                            and placed(row) and row["suggestion"].rstrip("\n") == fix))
    return counts


def ratio(n, d):
    return round(n / d, 4) if d else None


def evaluate(predict, prices=None):
    skills = review.load_skills()
    fixtures = list(cases())
    signature = json.dumps([fixtures, skills, review.SYSTEM], sort_keys=True).encode()
    totals = Counter()
    results = {}
    for name, files, expected in fixtures:
        usage = {}
        try:
            raw = predict(review.prepare(files), skills, on_usage=usage.update)
            rows = review.validate(raw, files, skills)
        except Exception as exc:
            results[name] = {"error": type(exc).__name__}
            totals["errors"] += 1
            continue
        counts = score(rows, expected)
        results[name] = dict(counts)
        totals.update(counts)
        if all(type(usage.get(k)) is int and usage[k] >= 0
               for k in ("prompt_tokens", "completion_tokens")):
            totals.update(metered=1, input_tokens=usage["prompt_tokens"],
                          output_tokens=usage["completion_tokens"])
    tp = totals["tp"]
    metrics = dict(precision=ratio(tp, tp + totals["fp"]), recall=ratio(tp, tp + totals["fn"]),
                   clean_false_positive_rate=ratio(totals["noisy"], totals["clean"]),
                   severity_agreement=ratio(totals["severity"], tp),
                   line_accuracy=ratio(totals["placed"], tp),
                   exact_suggestion_rate=ratio(totals["exact"], totals["suggested"]))
    if prices and totals["metered"] == len(fixtures):
        cost = totals["input_tokens"] * prices[0] + totals["output_tokens"] * prices[1]
        metrics["estimated_usd_per_review"] = cost / (1_000_000 * len(fixtures))
    return dict(suite=hashlib.sha256(signature).hexdigest(), cases=results, counts=dict(totals),
                metrics=metrics, complete=not totals["errors"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Send synthetic patches to LiteLLM")
    parser.add_argument("--prices", type=float, nargs=2, metavar=("INPUT", "OUTPUT"),
                        help="USD per million input and output tokens")
    args = parser.parse_args()
    if args.prices and (not args.live or any(p < 0 or not math.isfinite(p) for p in args.prices)):
        parser.error("Prices require --live and finite non-negative values")
    if args.live and not all(os.getenv(k) for k in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL")):
        parser.error("Set LLM_BASE_URL, LLM_API_KEY and LLM_MODEL for --live")

    def always_clean(files, skills, **kwargs):
        return {"findings": []}

    report = evaluate(review.infer if args.live else always_clean, args.prices)
    if args.prices:
        report["usd_per_million_tokens"] = dict(input=args.prices[0], output=args.prices[1])
    report["model"] = os.environ["LLM_MODEL"] if args.live else "offline-always-clean"
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
