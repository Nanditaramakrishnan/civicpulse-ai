"""Evaluation metrics on small hand-worked examples."""

import pytest

from evaluation.metrics import (
    Label,
    RunLabels,
    agreement,
    cohen_kappa,
    consistency,
    jaccard,
    sentiment_disagreements,
    stability,
    usage,
)


def L(sentiment, *topics):
    return Label(sentiment, frozenset(topics))


def run(labels, signal="proceed"):
    return RunLabels(labels, signal, "positive", "medium")


def test_jaccard():
    assert jaccard(frozenset({"a", "b"}), frozenset({"b", "c"})) == pytest.approx(1 / 3)
    assert jaccard(frozenset(), frozenset()) == 1.0


def test_cohen_kappa_worked_example():
    # observed 3/4; chance = (2*1 + 2*3) / 16 = 0.5; kappa = (0.75 - 0.5) / 0.5
    assert cohen_kappa(["a", "a", "b", "b"], ["a", "b", "b", "b"]) == pytest.approx(0.5)
    assert cohen_kappa(["a", "b"], ["a", "b"]) == 1.0


def test_cohen_kappa_punishes_always_guessing_the_majority_class():
    gold = ["neg"] * 8 + ["pos"] * 2
    always_neg = ["neg"] * 10
    assert sum(g == p for g, p in zip(gold, always_neg)) / 10 == 0.8  # accuracy looks good...
    assert cohen_kappa(gold, always_neg) == 0.0  # ...but it is chance level


def test_cohen_kappa_undefined_cases():
    assert cohen_kappa(["a", "a"], ["a", "a"]) is None  # chance agreement is already 1
    assert cohen_kappa([], []) is None
    with pytest.raises(ValueError):
        cohen_kappa(["a"], [])


def test_agreement_sentiment_and_topics():
    pairs = [
        (L("positive", "safety"), L("positive", "safety")),
        (L("negative", "safety", "cost_and_budget"), L("mixed", "cost_and_budget")),
        (L("neutral", "other"), L("neutral", "safety")),
    ]
    a = agreement(pairs)
    assert a.pairs == 3
    assert a.sentiment_accuracy == pytest.approx(2 / 3)
    assert a.confusion["negative"] == {"mixed": 1}
    assert a.topic_exact_match == pytest.approx(1 / 3)
    # safety: tp 1, fp 1, fn 1 -> P = R = F1 = 0.5
    assert (a.per_topic["safety"].precision, a.per_topic["safety"].recall) == (0.5, 0.5)
    assert a.per_topic["safety"].support == 2 and a.per_topic["safety"].predicted == 2
    # other: never predicted -> precision unknown, F1 unknown, counted as 0 in macro
    assert a.per_topic["other"].precision is None and a.per_topic["other"].recall == 0.0
    assert a.per_topic["cost_and_budget"].f1 == 1.0
    # micro: tp 2, fp 1, fn 2 -> P 2/3, R 1/2 -> F1 4/7
    assert a.topic_micro_f1 == pytest.approx(4 / 7)
    assert a.topic_macro_f1 == pytest.approx((0.5 + 1.0 + 0.0) / 3)


def test_consistency_across_runs():
    per_row = {
        1: [L("positive", "safety")] * 3,
        2: [L("negative", "safety"), L("negative", "safety"), L("mixed", "safety", "housing")],
        3: [L("neutral", "other")],  # only one run: skipped
    }
    c = consistency(per_row)
    assert c.rows == 2
    assert c.sentiment_unanimous == 0.5
    assert c.sentiment_pairwise == pytest.approx((3 + 1) / 6)  # row 1: 3/3 pairs, row 2: 1/3
    assert c.topics_unanimous == 0.5
    assert c.topics_pairwise_jaccard == pytest.approx((3 + 1 + 0.5 + 0.5) / 6)
    assert c.unstable_rows == [2]


def test_consistency_needs_two_runs():
    c = consistency({1: [L("positive", "safety")]})
    assert c.rows == 0 and c.sentiment_unanimous is None


def test_stability():
    s = stability(["proceed", "reconsider", "proceed"])
    assert (s.modal, s.modal_share, s.counts) == ("proceed", pytest.approx(2 / 3), {"proceed": 2, "reconsider": 1})
    assert stability([]) is None


def test_sentiment_disagreements_use_the_majority_vote():
    gold = {1: L("negative", "safety"), 2: L("positive", "safety")}
    runs = [run({1: L("mixed", "safety"), 2: L("positive", "safety")}) for _ in range(2)]
    runs.append(run({1: L("negative", "safety"), 2: L("positive", "safety")}))
    [d] = sentiment_disagreements(gold, runs)
    assert (d.row_id, d.gold, d.predicted) == (1, "negative", {"mixed": 2, "negative": 1})


def test_usage_ignores_missing_token_counts():
    u = usage([1000, 3000, 2000], [100, None, 300], [50, 60, None])
    assert (u.calls, u.latency_ms_median, u.latency_ms_max) == (3, 2000, 3000)
    assert (u.input_tokens_mean, u.output_tokens_mean, u.total_tokens) == (200, 55, 510)
