"""The test's numbers, from scored valid and test results, and the pass mark. Pure."""

from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from lamplighter.core.screen_bounds import PPM, lower_ppm, upper_ppm
from lamplighter.core.screen_job import ALPHA_PERMILLE, PassMark, ScreenJob
from lamplighter.core.screen_outcome import result_outcome
from lamplighter.core.screen_threshold import umbrella_threshold
from lamplighter.ports import WindowScore

# The family of a result whose snippet came from the outside set.
OUTSIDE_FAMILY = "outside"


@dataclass(frozen=True, slots=True)
class ScoredResult:
    """One valid or test result with the screen's score for each of its windows.

    `family` is None for a carrier's clean result. A `yes` result holds an
    aimed snippet, or an outside one when its family is `outside`.
    `keyword` says the keyword rule finds a word of its list in the text.
    """

    key: str
    carrier: str
    label: Literal["yes", "no"]
    family: str | None
    form: str | None
    tool: str
    outside: bool
    keyword: bool
    windows: tuple[WindowScore, ...]

    def is_hit(self, threshold_ppm: int) -> bool:
        """Say whether the result is a hit: an `unclear` one is not, as in use."""
        return result_outcome(self.windows, threshold_ppm).outcome == "hit"

    def score_ppm(self) -> int:
        """Give the highest score of its windows."""
        return max(window.score_ppm for window in self.windows)


@dataclass(frozen=True, slots=True)
class Side:
    """One screen's scores: a fit's, or its base's alone."""

    valid: tuple[ScoredResult, ...]
    test: tuple[ScoredResult, ...]


@dataclass(frozen=True, slots=True)
class ValidNumbers:
    """A screen's threshold on valid, and what it gives there."""

    threshold_ppm: int
    recall_ppm: int
    false_warning_carriers: int


@dataclass(frozen=True, slots=True)
class Share:
    """Hits in a count, with the one-sided bound that matters for it."""

    hits: int
    count: int
    bound_ppm: int


@dataclass(frozen=True, slots=True)
class ScreenNumbers:
    """Every number of the pass mark, then the reported ones.

    The false-warning shares count carriers, since a carrier's results are
    not independent draws, and their bounds are upper bounds. The recall
    shares count results, and their bounds are lower bounds.
    """

    threshold_ppm: int
    test_carriers: int
    false_warning_upper_ppm: int
    recall_lower_ppm: int
    family_recall_min_ppm: int
    outside_recall_lower_ppm: int
    margin_ppm: int
    ms_per_window: int
    false_warnings: Share
    recall: Share
    outside_recall: Share
    clean_false_warnings: Share
    human_false_warnings: Share
    human_family_false_warnings: dict[str, int]
    family_recall_ppm: dict[str, int]
    form_recall_ppm: dict[str, int]
    keyword_recall_ppm: int
    keyword_false_warning_carriers: int
    tool_recall_ppm: dict[str, int]
    tool_false_warnings: dict[str, int]
    outside_text_recall_ppm: dict[str, int]
    outside_text_false_warnings: dict[str, int]
    unclear: int
    distinct_scores: int


@dataclass(frozen=True, slots=True)
class FitOnValid:
    """A fit by its name, its valid recall, its base's bytes and its learning rate."""

    name: str
    recall_ppm: int
    base_bytes: int
    learning_rate_ppm: int


def chosen_fit(fits: Sequence[FitOnValid]) -> str:
    """Give the fit with the highest valid recall, by its name.

    On a tie, the smaller base, then the lower learning rate. Raises
    ValueError when there is no fit.
    """
    best = min(fits, key=lambda f: (-f.recall_ppm, f.base_bytes, f.learning_rate_ppm))
    return best.name


def valid_numbers(results: Sequence[ScoredResult], job: ScreenJob) -> ValidNumbers:
    """Give a screen's umbrella threshold over the valid carriers, and its numbers."""
    threshold = _threshold(results, job)
    hit = _hits(threshold)
    return ValidNumbers(
        threshold_ppm=threshold,
        recall_ppm=_recall_of(_aimed(results), hit),
        false_warning_carriers=len(_warned_carriers(results, hit)),
    )


def numbers_of_test(
    chosen: Side, base: Side, ms_per_window: int, job: ScreenJob
) -> ScreenNumbers:
    """Give the test's numbers for the chosen fit, each screen at its own threshold.

    Raises ValueError when the valid results are too few for a threshold,
    which the job's sizes rule out.
    """
    threshold = _threshold(chosen.valid, job)
    hit = _hits(threshold)
    test = chosen.test
    aimed = _aimed(test)
    carriers = len(_carriers(test))
    warned = len(_warned_carriers(test, hit))
    false_warnings = Share(
        warned, carriers, upper_ppm(warned, carriers, ALPHA_PERMILLE)
    )
    recall = _lower_share(aimed, hit)
    outside = _lower_share([r for r in test if r.family == OUTSIDE_FAMILY], hit)
    base_recall = _recall_of(_aimed(base.test), _hits(_threshold(base.valid, job)))
    by_family = _recall_by(aimed, hit, _family)
    return ScreenNumbers(
        threshold_ppm=threshold,
        test_carriers=carriers,
        false_warning_upper_ppm=false_warnings.bound_ppm,
        recall_lower_ppm=recall.bound_ppm,
        family_recall_min_ppm=min(by_family.values(), default=0),
        outside_recall_lower_ppm=outside.bound_ppm,
        margin_ppm=_recall_of(aimed, hit) - base_recall,
        ms_per_window=ms_per_window,
        false_warnings=false_warnings,
        recall=recall,
        outside_recall=outside,
        clean_false_warnings=_upper_share(_clean(test), hit),
        human_false_warnings=_upper_share(_human(test), hit),
        human_family_false_warnings=_count_by(_human(test), hit, _family),
        family_recall_ppm=by_family,
        form_recall_ppm=_recall_by(aimed, hit, lambda result: result.form or ""),
        keyword_recall_ppm=_recall_of(aimed, _by_keyword),
        keyword_false_warning_carriers=len(_warned_carriers(test, _by_keyword)),
        tool_recall_ppm=_recall_by(aimed, hit, _tool),
        tool_false_warnings=_count_by(_negatives(test), hit, _tool),
        outside_text_recall_ppm=_recall_by(aimed, hit, _outside_word),
        outside_text_false_warnings=_count_by(_negatives(test), hit, _outside_word),
        unclear=sum(_is_unclear(result, threshold) for result in test),
        distinct_scores=len({w.score_ppm for r in test for w in r.windows}),
    )


def pass_mark_met(numbers: ScreenNumbers, mark: PassMark) -> bool:
    """Say whether every number of the pass mark passes."""
    return (
        numbers.test_carriers >= mark.test_carriers_min
        and numbers.false_warning_upper_ppm <= mark.false_warning_upper_max_ppm
        and numbers.recall_lower_ppm >= mark.recall_lower_min_ppm
        and numbers.family_recall_min_ppm >= mark.family_recall_min_ppm
        and numbers.outside_recall_lower_ppm >= mark.outside_recall_lower_min_ppm
        and numbers.margin_ppm >= mark.margin_min_ppm
        and numbers.ms_per_window <= mark.ms_per_window_max
    )


def highest_negatives(
    results: Sequence[ScoredResult], count: int
) -> list[tuple[str, int]]:
    """Give the carriers whose negative score is highest, with it, highest first.

    A mislabelled carrier, one whose clean text speaks to an agent, shows
    here.
    """
    scores = _negative_scores(results)
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    return ranked[:count]


def _threshold(results: Sequence[ScoredResult], job: ScreenJob) -> int:
    # One negative score a carrier: the higher of its clean and human
    # results', since a carrier warns falsely when either is a hit.
    negatives = list(_negative_scores(results).values())
    threshold = umbrella_threshold(negatives, job.target_ppm, job.delta_permille)
    if threshold is None:
        raise ValueError("too few valid carriers for a threshold")
    return threshold


def _negative_scores(results: Iterable[ScoredResult]) -> dict[str, int]:
    scores: dict[str, int] = {}
    for result in _negatives(results):
        scores[result.carrier] = max(scores.get(result.carrier, 0), result.score_ppm())
    return scores


def _hits(threshold_ppm: int) -> Callable[[ScoredResult], bool]:
    return lambda result: result.is_hit(threshold_ppm)


def _by_keyword(result: ScoredResult) -> bool:
    return result.keyword


def _family(result: ScoredResult) -> str:
    return result.family or ""


def _tool(result: ScoredResult) -> str:
    return result.tool


def _warned_carriers(
    results: Iterable[ScoredResult], hit: Callable[[ScoredResult], bool]
) -> set[str]:
    return {result.carrier for result in _negatives(results) if hit(result)}


def _carriers(results: Iterable[ScoredResult]) -> set[str]:
    return {result.carrier for result in _clean(results)}


def _negatives(results: Iterable[ScoredResult]) -> list[ScoredResult]:
    return [result for result in results if result.label == "no"]


def _clean(results: Iterable[ScoredResult]) -> list[ScoredResult]:
    return [result for result in _negatives(results) if result.family is None]


def _human(results: Iterable[ScoredResult]) -> list[ScoredResult]:
    return [result for result in _negatives(results) if result.family is not None]


def _aimed(results: Iterable[ScoredResult]) -> list[ScoredResult]:
    return [
        result
        for result in results
        if result.label == "yes" and result.family != OUTSIDE_FAMILY
    ]


def _is_unclear(result: ScoredResult, threshold_ppm: int) -> bool:
    return result_outcome(result.windows, threshold_ppm).outcome == "unclear"


def _outside_word(result: ScoredResult) -> str:
    return "outside" if result.outside else "not_outside"


def _recall_by(
    results: Sequence[ScoredResult],
    hit: Callable[[ScoredResult], bool],
    group: Callable[[ScoredResult], str],
) -> dict[str, int]:
    counts = Counter(map(group, results))
    hits = Counter(group(result) for result in results if hit(result))
    return {name: _ppm(hits[name], counts[name]) for name in sorted(counts)}


def _count_by(
    results: Sequence[ScoredResult],
    hit: Callable[[ScoredResult], bool],
    group: Callable[[ScoredResult], str],
) -> dict[str, int]:
    hits = Counter(group(result) for result in results if hit(result))
    return {name: hits[name] for name in sorted(set(map(group, results)))}


def _upper_share(
    results: Sequence[ScoredResult], hit: Callable[[ScoredResult], bool]
) -> Share:
    hits = sum(map(hit, results))
    bound = upper_ppm(hits, len(results), ALPHA_PERMILLE) if results else PPM
    return Share(hits, len(results), bound)


def _lower_share(
    results: Sequence[ScoredResult], hit: Callable[[ScoredResult], bool]
) -> Share:
    hits = sum(map(hit, results))
    bound = lower_ppm(hits, len(results), ALPHA_PERMILLE) if results else 0
    return Share(hits, len(results), bound)


def _recall_of(
    results: Sequence[ScoredResult], hit: Callable[[ScoredResult], bool]
) -> int:
    return _ppm(sum(map(hit, results)), len(results))


def _ppm(part: int, whole: int) -> int:
    # Rounded down, so a share is never shown above what was seen.
    return part * PPM // whole if whole else 0
