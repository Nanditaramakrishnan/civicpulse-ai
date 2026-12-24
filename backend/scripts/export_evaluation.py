"""Write a compact copy of the evaluation results for the frontend's Evaluation page.

Run from backend/ after `python -m evaluation.run_eval report`:
    python -m scripts.export_evaluation

The frontend is built on its own (Vercel only sees frontend/), so it gets this
small file instead of reading backend/evaluation/results/ directly.
tests/test_evaluation_export.py fails if the copy is out of date.
"""

import json
import sys
from pathlib import Path

from evaluation.run_eval import RESULTS_DIR
from evaluation.testset import SPLITS
from llm.prompt import PROMPT_VERSION

OUTPUT = Path(__file__).resolve().parents[2] / "frontend" / "src" / "data" / "evaluation.json"
# A prompt version's split counts as complete when every survey has this many successful runs.
RUNS_PER_SURVEY = 3


def _split(raw: dict) -> dict:
    agreement, consistency = raw["agreement"], raw["consistency"]
    surveys = raw["surveys"]
    # Stability needs 2+ runs of a survey to compare; null until then.
    measured = bool(consistency and consistency["rows"])
    signal_shares = [s["decision_signal"]["modal_share"] for s in surveys if s["successful_runs"] >= 2]
    return {
        "surveys": [{"title": s["title"], "responses": s["responses"], "successful_runs": s["successful_runs"]} for s in surveys],
        "successful_runs": sum(s["successful_runs"] for s in surveys),
        "expected_runs": RUNS_PER_SURVEY * len(surveys),
        "complete": all(s["successful_runs"] >= RUNS_PER_SURVEY for s in surveys),
        "valid_rate": raw["validity"]["rate"],
        "invalid": raw["validity"]["invalid"],
        "labeled_pairs": agreement and agreement["pairs"],
        "sentiment_accuracy": agreement and agreement["sentiment_accuracy"],
        "sentiment_kappa": agreement and agreement["sentiment_kappa"],
        "confusion": agreement and agreement["confusion"],
        "topic_micro_f1": agreement and agreement["topic_micro_f1"],
        "topic_exact_match": agreement and agreement["topic_exact_match"],
        "per_topic": agreement and agreement["per_topic"],
        "sentiment_stable": consistency["sentiment_unanimous"] if measured else None,
        "topics_stable": consistency["topics_unanimous"] if measured else None,
        "decision_signal_stable": min(signal_shares) if signal_shares else None,
        "latency_ms_median": raw["usage"] and raw["usage"]["latency_ms_median"],
    }


def render(results_dir: Path = RESULTS_DIR) -> str:
    versions = []
    for path in sorted(results_dir.glob("*__*__*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        versions.append(
            {
                "provider": raw["provider"],
                "model": raw["model"],
                "prompt_version": raw["prompt_version"],
                "splits": {name: _split(raw["splits"][name]) for name in SPLITS if name in raw["splits"]},
            }
        )
    # The prompt officials' analyses use, so the website can quote its scores.
    data = {"production_prompt": PROMPT_VERSION, "runs_per_survey": RUNS_PER_SURVEY, "versions": versions}
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def main() -> int:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(render(), encoding="utf-8")
    print(f"Wrote {OUTPUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
