"""Bounded revision and a paired release gate."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Review:
    accepted: bool
    feedback: tuple[str, ...]


def improve(
    initial: str,
    evaluate: Callable[[str], Review],
    revise: Callable[[str, tuple[str, ...]], str],
    *,
    max_revisions: int = 1,
) -> str | None:
    if max_revisions < 0:
        raise ValueError("Revision limit must be nonnegative.")
    draft = initial
    for attempt in range(max_revisions + 1):
        review = evaluate(draft)
        if review.accepted:
            return draft
        if attempt < max_revisions:
            draft = revise(draft, review.feedback)
    return None


@dataclass(frozen=True)
class EvalCase:
    name: str
    request: str
    expected_route: str
    critical: bool = False


@dataclass(frozen=True)
class GateResult:
    release: bool
    baseline_passes: int
    candidate_passes: int
    regressions: tuple[str, ...]
    critical_failures: tuple[str, ...]


def release_gate(
    cases: Sequence[EvalCase],
    baseline: Callable[[str], str],
    candidate: Callable[[str], str],
) -> GateResult:
    if not cases:
        raise ValueError("At least one evaluation case is required.")
    baseline_passes = candidate_passes = 0
    regressions, critical_failures = [], []
    for case in cases:
        old_ok = baseline(case.request) == case.expected_route
        new_ok = candidate(case.request) == case.expected_route
        baseline_passes += old_ok
        candidate_passes += new_ok
        if old_ok and not new_ok:
            regressions.append(case.name)
        if case.critical and not new_ok:
            critical_failures.append(case.name)
    return GateResult(
        release=(
            candidate_passes > 0 and not regressions and not critical_failures
        ),
        baseline_passes=baseline_passes,
        candidate_passes=candidate_passes,
        regressions=tuple(regressions),
        critical_failures=tuple(critical_failures),
    )
