# Evaluating Tanuki

Run from the repository root. Each skill has one deliberately defective change and a paired clean change. The examples cover a shipping threshold, password logging, metric cardinality and a missing empty-input test. The runner sends only the numbered patches and the standard review prompt and skills to inference. Expected answers stay local.

## Offline checks

```sh
python -m unittest -v test_evals
python -m evals.runner
```

The [offline control](offline-control.json) always returns zero findings. It misses all four defects and flags none of the four clean patches. Precision is undefined. The tests also pass reference answers through production validation to check that all four expected findings can be scored. Neither check measures a real model.

## Capture a live baseline

Use the review job's HTTPS LLM_BASE_URL, LLM_API_KEY and LLM_MODEL environment variables. Each run makes eight inference requests plus any transient retries and may incur charges. No GitLab token is needed.

```sh
python -m evals.runner --live > baseline.json
```

Optionally supply `--prices INPUT OUTPUT` with the actual USD rates per million input and output tokens. Estimated cost per review appears only when every case has usage data. It excludes retries, caching discounts and gateway fees.

Record the Git commit with each report. The suite hash covers the cases, system prompt and skills. When comparing prompt or skill changes, verify the cases and scorer stayed the same. Only compare complete runs. An invalid response or failed request marks its case as an error, excludes it from metrics and makes the command exit nonzero. Reports contain counts and error classes, without raw model output.

## Reading the scores

- A detection matches the expected skill, rule and path. Each positive case awards at most one true positive. Extra validated predictions count as false positives. A missed expected finding counts as a false negative.
- Precision measures the share of predictions that matched. Recall measures the share of expected findings detected. The clean false positive rate counts clean cases with any finding.
- Line accuracy requires a valid span covering the expected line. Severity agreement checks the rule-derived severity against the fixture label. Tanuki sets severity in Python.
- Exact suggestion rate compares emitted, renderable suggestions on matched cases with reference fixes. A missing suggestion gets no score. Equivalent alternatives can differ from the reference. This check does not execute generated code or evaluate the explanation.
- Undefined rates are null. With only four positive and four clean cases, a single miss changes recall by 25 percentage points. Use these results as a smoke test and inspect unexpected cases before drawing broader conclusions.

Add pairs in `cases.py` and update the fixture counts in `test_evals.py`. To refresh the offline control after changing inputs, run `python -m evals.runner > evals/offline-control.json`.
