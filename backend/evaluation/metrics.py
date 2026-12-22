"""Evaluation metrics. Pure functions: no database, no network, easy to unit-test.

Three questions, kept separate on purpose:
- Agreement: do the model's per-response labels match the hand labels?
- Consistency: does the model give the same answer when run again on identical input?
- Stability of the advisory fields (decision_signal, overall_sentiment, confidence).
"""

from collections import Counter
from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from statistics import mean, median


@dataclass(frozen=True)
class Label:
    sentiment: str
    topics: frozenset[str]


@dataclass(frozen=True)
class RunLabels:
    """One successful run, with labels keyed by the test set's own row id."""

    labels: dict[int, Label]
    decision_signal: str
    overall_sentiment: str
    confidence: str


# ---------------------------------------------------------------- building blocks


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    """Overlap of two topic sets: 1.0 = identical, 0.0 = nothing in common."""
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def cohen_kappa(gold: Sequence[Hashable], predicted: Sequence[Hashable]) -> float | None:
    """Agreement corrected for chance: 1 = perfect, 0 = no better than chance.

    Accuracy alone flatters a model when one class dominates (if 80% of
    responses are negative, always answering "negative" scores 80%).
    None when chance agreement is already 1, i.e. kappa is undefined.
    """
    if len(gold) != len(predicted):
        raise ValueError("gold and predicted must be the same length")
    n = len(gold)
    if n == 0:
        return None
    observed = sum(g == p for g, p in zip(gold, predicted)) / n
    gold_counts, pred_counts = Counter(gold), Counter(predicted)
    expected = sum(gold_counts[c] * pred_counts[c] for c in gold_counts) / (n * n)
    if expected == 1:
        return None
    return (observed - expected) / (1 - expected)


@dataclass(frozen=True)
class Stability:
    """How often repeated runs gave the same value for one field."""

    counts: dict[str, int]
    modal: str
    modal_share: float  # 1.0 = every run gave the same value


def stability(values: Sequence[str]) -> Stability | None:
    if not values:
        return None
    counts = Counter(values)
    modal, top = counts.most_common(1)[0]
    return Stability(dict(sorted(counts.items())), modal, top / len(values))


def _f1(tp: int, fp: int, fn: int) -> tuple[float | None, float | None, float | None]:
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    if precision is None or recall is None:
        f1 = None
    elif precision + recall == 0:
        f1 = 0.0
    else:
        f1 = 2 * precision * recall / (precision + recall)
    return precision, recall, f1


# ---------------------------------------------------------------- agreement with hand labels


@dataclass(frozen=True)
class TopicScore:
    precision: float | None
    recall: float | None
    f1: float | None
    support: int  # times the hand labels used this topic (summed over runs)
    predicted: int  # times the model used it (summed over runs)


@dataclass(frozen=True)
class Agreement:
    """Model labels vs hand labels, pooled over every (run, response) pair."""

    pairs: int
    sentiment_accuracy: float | None
    sentiment_kappa: float | None
    confusion: dict[str, dict[str, int]]  # gold sentiment -> predicted sentiment -> count
    topic_exact_match: float | None  # predicted topic set == gold topic set
    topic_mean_jaccard: float | None
    topic_micro_f1: float | None
    topic_macro_f1: float | None  # mean over topics that appear in gold or predictions
    per_topic: dict[str, TopicScore]


def agreement(pairs: Sequence[tuple[Label, Label]]) -> Agreement:
    """`pairs`: (hand label, model label), one per response per run."""
    gold_s: list[str] = []
    pred_s: list[str] = []
    exact: list[bool] = []
    overlaps: list[float] = []
    tp: Counter[str] = Counter()
    fp: Counter[str] = Counter()
    fn: Counter[str] = Counter()
    confusion: dict[str, Counter[str]] = {}

    for truth, pred in pairs:
        gold_s.append(truth.sentiment)
        pred_s.append(pred.sentiment)
        confusion.setdefault(truth.sentiment, Counter())[pred.sentiment] += 1
        exact.append(pred.topics == truth.topics)
        overlaps.append(jaccard(pred.topics, truth.topics))
        for topic in pred.topics & truth.topics:
            tp[topic] += 1
        for topic in pred.topics - truth.topics:
            fp[topic] += 1
        for topic in truth.topics - pred.topics:
            fn[topic] += 1

    per_topic = {}
    for topic in sorted(set(tp) | set(fp) | set(fn)):
        p, r, f = _f1(tp[topic], fp[topic], fn[topic])
        per_topic[topic] = TopicScore(p, r, f, support=tp[topic] + fn[topic], predicted=tp[topic] + fp[topic])
    _, _, micro = _f1(sum(tp.values()), sum(fp.values()), sum(fn.values()))
    # A topic the model never used but the labels did scores F1 = 0, not "unknown".
    macro_parts = [s.f1 if s.f1 is not None else 0.0 for s in per_topic.values()]

    n = len(gold_s)
    return Agreement(
        pairs=n,
        sentiment_accuracy=sum(g == p for g, p in zip(gold_s, pred_s)) / n if n else None,
        sentiment_kappa=cohen_kappa(gold_s, pred_s),
        confusion={g: dict(sorted(c.items())) for g, c in sorted(confusion.items())},
        topic_exact_match=mean(exact) if exact else None,
        topic_mean_jaccard=mean(overlaps) if overlaps else None,
        topic_micro_f1=micro,
        topic_macro_f1=mean(macro_parts) if macro_parts else None,
        per_topic=per_topic,
    )


# ---------------------------------------------------------------- consistency across runs


@dataclass(frozen=True)
class Consistency:
    """Same input, several runs: how often does the model repeat itself?

    Pairwise scores compare every pair of runs; "unanimous" means all runs agree.
    Rows seen in fewer than two runs are skipped; None when no row qualifies.
    """

    rows: int
    sentiment_unanimous: float | None
    sentiment_pairwise: float | None
    topics_unanimous: float | None
    topics_pairwise_jaccard: float | None
    unstable_rows: list[Hashable]  # rows whose sentiment changed between runs


def consistency(per_row: Mapping[Hashable, Sequence[Label]]) -> Consistency:
    """`per_row`: for each response, its label from every run."""
    s_unanimous, t_unanimous, s_pairs, t_pairs, unstable = [], [], [], [], []
    for row, labels in per_row.items():
        if len(labels) < 2:
            continue
        same_sentiment = len({l.sentiment for l in labels}) == 1
        s_unanimous.append(same_sentiment)
        t_unanimous.append(len({l.topics for l in labels}) == 1)
        if not same_sentiment:
            unstable.append(row)
        for a, b in combinations(labels, 2):
            s_pairs.append(a.sentiment == b.sentiment)
            t_pairs.append(jaccard(a.topics, b.topics))
    return Consistency(
        rows=len(s_unanimous),
        sentiment_unanimous=mean(s_unanimous) if s_unanimous else None,
        sentiment_pairwise=mean(s_pairs) if s_pairs else None,
        topics_unanimous=mean(t_unanimous) if t_unanimous else None,
        topics_pairwise_jaccard=mean(t_pairs) if t_pairs else None,
        unstable_rows=unstable,
    )


# ---------------------------------------------------------------- error analysis


@dataclass(frozen=True)
class Disagreement:
    row_id: int
    gold: str
    predicted: dict[str, int]  # sentiment -> number of runs


def sentiment_disagreements(gold: dict[int, Label], runs: Sequence[RunLabels]) -> list[Disagreement]:
    """Rows where the most common predicted sentiment differs from the hand label."""
    found = []
    for row_id, truth in sorted(gold.items()):
        votes = Counter(run.labels[row_id].sentiment for run in runs)
        if votes and votes.most_common(1)[0][0] != truth.sentiment:
            found.append(Disagreement(row_id, truth.sentiment, dict(votes.most_common())))
    return found


# ---------------------------------------------------------------- cost and speed


@dataclass(frozen=True)
class Usage:
    calls: int
    latency_ms_median: float | None
    latency_ms_max: int | None
    input_tokens_mean: float | None
    output_tokens_mean: float | None
    total_tokens: int


def usage(latencies_ms: Sequence[int], input_tokens: Sequence[int | None], output_tokens: Sequence[int | None]) -> Usage:
    ins = [t for t in input_tokens if t is not None]
    outs = [t for t in output_tokens if t is not None]
    return Usage(
        calls=len(latencies_ms),
        latency_ms_median=median(latencies_ms) if latencies_ms else None,
        latency_ms_max=max(latencies_ms) if latencies_ms else None,
        input_tokens_mean=mean(ins) if ins else None,
        output_tokens_mean=mean(outs) if outs else None,
        total_tokens=sum(ins) + sum(outs),
    )
