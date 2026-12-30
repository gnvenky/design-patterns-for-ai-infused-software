"""Retrieval-augmented generation, structured output, and persistent memory."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
import re


@dataclass(frozen=True)
class Access:
    tenant: str
    account: str
    scopes: frozenset[str]


@dataclass(frozen=True)
class Policy:
    evidence_id: str
    tenant: str
    scope: str
    title: str
    excerpt: str
    current: bool = True


@dataclass(frozen=True)
class CitedAnswer:
    text: str
    evidence_ids: tuple[str, ...]


def retrieve(
    question: str, access: Access, policies: Iterable[Policy], limit: int = 3
) -> tuple[Policy, ...]:
    """Filter by access and revision before ranking a small corpus."""
    terms = set(re.findall(r"\w+", question.lower()))
    matches = []
    for policy in policies:
        if (
            policy.tenant != access.tenant
            or policy.scope not in access.scopes
            or not policy.current
        ):
            continue
        title_terms = set(re.findall(r"\w+", policy.title.lower()))
        score = len(terms & title_terms)
        if score:
            matches.append((score, policy))
    matches.sort(key=lambda match: (-match[0], match[1].evidence_id))
    return tuple(policy for _, policy in matches[:limit])


def grounded_answer(
    question: str,
    evidence: tuple[Policy, ...],
    draft: Callable[[str, tuple[Policy, ...]], CitedAnswer],
) -> CitedAnswer | None:
    if not evidence:
        return None
    answer = draft(question, evidence)
    available_ids = {policy.evidence_id for policy in evidence}
    if not answer.evidence_ids or not set(answer.evidence_ids) <= available_ids:
        return None
    return answer


@dataclass(frozen=True)
class Ticket:
    intent: str
    order_id: str | None


def parse_ticket(payload: Mapping[str, object]) -> Ticket:
    """Treat schema and domain checks as a boundary around model output."""
    if not isinstance(payload, Mapping) or set(payload) != {"intent", "order_id"}:
        raise ValueError("Expected intent and order_id.")
    intent = payload["intent"]
    order_id = payload["order_id"]
    if not isinstance(intent, str) or intent not in (
        "policy", "delivery", "unclear"
    ):
        raise ValueError("Unknown ticket intent.")
    if order_id is not None and (
        not isinstance(order_id, str)
        or re.fullmatch(r"O-[0-9]{4}", order_id) is None
    ):
        raise ValueError("Invalid order reference.")
    return Ticket(intent, order_id)


@dataclass(frozen=True)
class Preference:
    value: str
    expires_at: datetime


class PreferenceStore:
    """An in-memory substitute for the repository used across sessions."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, str, str], Preference] = {}

    def remember_confirmed(
        self, access: Access, name: str, value: str, expires_at: datetime
    ) -> None:
        self._records[(access.tenant, access.account, name)] = Preference(
            value, expires_at
        )

    def recall(self, access: Access, name: str, now: datetime) -> str | None:
        record = self._records.get((access.tenant, access.account, name))
        if record is not None and now < record.expires_at:
            return record.value
        return None

    def forget(self, access: Access, name: str) -> None:
        self._records.pop((access.tenant, access.account, name), None)
