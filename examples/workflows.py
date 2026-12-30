"""Routing, chaining, parallelization, delegation, and an agent loop."""

from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from time import monotonic

from .actions import ToolRequest, ToolUnavailable
from .context import Ticket


def route(ticket: Ticket, handlers: Mapping[str, Callable[[Ticket], str]]) -> str:
    if ticket.intent == "delivery" and ticket.order_id is None:
        return handlers["unclear"](ticket)
    return handlers.get(ticket.intent, handlers["unclear"])(ticket)


@dataclass(frozen=True)
class Draft:
    reported_status: str
    customer_message: str


def run_chain(
    order_id: str,
    *,
    lookup: Callable[[str], str | None],
    draft: Callable[[str], Draft],
) -> Draft | None:
    status = lookup(order_id)
    if status is None:
        return None
    reply = draft(status)
    if reply.reported_status != status or not reply.customer_message.strip():
        return None
    # The reviewer checks the prose before it can be sent.
    return reply


def run_parallel(
    jobs: Mapping[str, Callable[[], str]], *, max_workers: int = 2
) -> dict[str, str]:
    """Submit each independent job before collecting results in input order."""
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {name: executor.submit(job) for name, job in jobs.items()}
        return {name: future.result() for name, future in futures.items()}


def coordinate_workers(
    proposed_jobs: Sequence[str],
    workers: Mapping[str, Callable[[], str]],
    *,
    max_jobs: int = 3,
) -> dict[str, str]:
    if (
        not proposed_jobs
        or len(proposed_jobs) > max_jobs
        or len(set(proposed_jobs)) != len(proposed_jobs)
        or any(job not in workers for job in proposed_jobs)
    ):
        raise ValueError("The proposed worker plan is invalid.")
    return run_parallel({name: workers[name] for name in proposed_jobs})


@dataclass(frozen=True)
class Observation:
    request: ToolRequest
    status: str


@dataclass(frozen=True)
class Finish:
    """Ask the application to assess whether the case can be finished."""


@dataclass(frozen=True)
class Investigation:
    outcome: str
    reason: str
    observations: tuple[Observation, ...]


def investigate(
    next_step: Callable[[tuple[Observation, ...], float], ToolRequest | Finish],
    execute: Callable[[ToolRequest, float], str],
    enough_evidence: Callable[[tuple[Observation, ...]], bool],
    *,
    max_steps: int = 4,
    time_budget: float = 2.0,
) -> Investigation:
    """Callbacks receive a remaining budget to use as their request timeout."""
    if max_steps < 0 or time_budget < 0:
        raise ValueError("Investigation budgets must be nonnegative.")
    deadline = monotonic() + time_budget
    observations: list[Observation] = []
    completed: set[ToolRequest] = set()
    reason = "step budget exhausted"
    for _ in range(max_steps):
        remaining = deadline - monotonic()
        if remaining <= 0:
            reason = "time budget exhausted"
            break
        try:
            decision = next_step(tuple(observations), remaining)
            remaining = deadline - monotonic()
            if remaining <= 0:
                reason = "time budget exhausted"
                break
            if isinstance(decision, Finish):
                recorded = tuple(observations)
                if enough_evidence(recorded):
                    return Investigation("ready", "evidence complete", recorded)
                reason = "evidence incomplete"
                break
            if not isinstance(decision, ToolRequest):
                reason = "invalid step proposal"
                break
            if decision in completed:
                reason = "repeated tool request"
                break
            status = execute(decision, remaining)
        except (ToolUnavailable, TimeoutError):
            reason = "tool or model unavailable"
            break
        observations.append(Observation(decision, status))
        completed.add(decision)
    return Investigation("escalate", reason, tuple(observations))
