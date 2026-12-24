import json

import pytest

from evaluation.run_eval import RESULTS_DIR
from scripts.export_evaluation import OUTPUT, render


def _report(prompt_version, runs_by_survey):
    surveys = [
        {"title": f"Survey {i}", "responses": 15, "successful_runs": runs,
         "decision_signal": {"modal_share": 1.0} if runs else None}
        for i, runs in enumerate(runs_by_survey)
    ]
    agreement = {"pairs": 15, "sentiment_accuracy": 0.8, "sentiment_kappa": 0.7, "confusion": {},
                 "topic_micro_f1": 0.6, "topic_exact_match": 0.3, "per_topic": {}}
    one_run = max(runs_by_survey) < 2
    return {
        "provider": "gemini", "model": "m", "prompt_version": prompt_version, "stale_runs_ignored": 0,
        "splits": {"dev": {
            "validity": {"rate": 1.0, "invalid": 0},
            "agreement": agreement if any(runs_by_survey) else None,
            "consistency": {"rows": 0 if one_run else 15, "sentiment_unanimous": 0.9, "topics_unanimous": 0.7},
            "usage": {"latency_ms_median": 1000},
            "surveys": surveys,
        }},
    }


def test_incomplete_runs_are_marked_and_stability_is_not_invented(tmp_path):
    (tmp_path / "gemini__m__v1.json").write_text(json.dumps(_report("v1", [3, 3])))
    (tmp_path / "gemini__m__v2.json").write_text(json.dumps(_report("v2", [1, 0])))
    v1, v2 = (v["splits"]["dev"] for v in json.loads(render(tmp_path))["versions"])

    assert (v1["complete"], v1["successful_runs"], v1["expected_runs"]) == (True, 6, 6)
    assert (v1["sentiment_stable"], v1["decision_signal_stable"]) == (0.9, 1.0)
    # One run can't show stability, so it is null rather than 0% or 100%.
    assert (v2["complete"], v2["successful_runs"], v2["expected_runs"]) == (False, 1, 6)
    assert (v2["sentiment_stable"], v2["topics_stable"], v2["decision_signal_stable"]) == (None, None, None)


@pytest.mark.skipif(not any(RESULTS_DIR.glob("*__*__*.json")), reason="no evaluation results yet")
def test_frontend_evaluation_copy_is_up_to_date():
    assert OUTPUT.exists() and OUTPUT.read_text(encoding="utf-8") == render(), (
        "Evaluation results changed. Run `python -m scripts.export_evaluation` in backend/."
    )
