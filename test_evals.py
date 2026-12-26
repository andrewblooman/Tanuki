import unittest
from unittest.mock import Mock

import review
from evals.cases import cases
from evals.runner import evaluate, score


def prediction(expected):
    skill, rule, _, path, line, fix = expected
    return dict(skill=skill, rule=rule, path=path, line=line, end_line=line,
                detail="Synthetic finding", suggestion=fix or "")


class EvaluationTests(unittest.TestCase):
    def test_reference_answers_and_usage(self):
        fixtures = list(cases())
        answers = iter(fixtures)
        self.assertEqual(len(set(name for name, _, _ in fixtures)), 8)
        self.assertEqual({e[0] for _, _, e in fixtures if e}, review.REQUIRED_SKILLS)

        def predict(files, skills, on_usage):
            _, patch, expected = next(answers)
            self.assertEqual(files, review.prepare(patch))
            on_usage(dict(prompt_tokens=100, completion_tokens=10))
            return {"findings": [prediction(expected)] if expected else []}

        report = evaluate(predict, (1, 2))
        self.assertTrue(report["complete"])
        self.assertEqual(report["counts"]["tp"], 4)
        self.assertEqual(report["counts"]["exact"], 3)
        for metric in ("precision", "recall", "severity_agreement", "line_accuracy",
                       "exact_suggestion_rate"):
            self.assertEqual(report["metrics"][metric], 1)
        self.assertAlmostEqual(report["metrics"]["estimated_usd_per_review"], 0.00012)

    def test_misses_and_unavailable_cost(self):
        report = evaluate(Mock(return_value={"findings": []}), (1, 2))
        self.assertEqual(report["counts"]["fn"], 4)
        self.assertIsNone(report["metrics"]["precision"])
        self.assertNotIn("estimated_usd_per_review", report["metrics"])

    def test_wrong_line_extra_match_and_clean_noise(self):
        _, files, expected = next(cases())
        item = prediction(expected)
        wrong = dict(item, line=99, end_line=99)
        rows = review.validate({"findings": [wrong, item]}, files, review.load_skills())
        self.assertEqual(score(rows[:1], expected)["placed"], 0)
        self.assertEqual(score(rows, expected)["fp"], 1)
        self.assertEqual(score(rows, expected)["placed"], 1)
        self.assertEqual(score(rows, None)["noisy"], 1)

    def test_errors_are_not_clean_reviews(self):
        for predict in (Mock(side_effect=ValueError("sensitive")), Mock(return_value={})):
            report = evaluate(predict)
            self.assertFalse(report["complete"])
            self.assertEqual(report["counts"], {"errors": 8})
            self.assertNotIn("sensitive", str(report))
            self.assertIsNone(report["metrics"]["clean_false_positive_rate"])
