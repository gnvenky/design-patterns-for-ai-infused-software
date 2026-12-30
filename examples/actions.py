"""Typed tool calls and exact-payload approval before sending a reply."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
import re
from threading import Lock

from .context import Access


@dataclass(frozen=True)
class Parcel:
    parcel_id: str
    tenant: str
    account: str
    status: str


@dataclass(frozen=True)
class ToolRequest:
    name: str
    parcel_id: str


class ToolUnavailable(Exception):
    """A user-safe failure independent of parcel existence."""


def call_tool(
    request: ToolRequest, access: Access, parcels: Mapping[str, Parcel]
) -> str:
    if (
        request.name != "get_parcel_status"
        or "parcel:read" not in access.scopes
        or not isinstance(request.parcel_id, str)
        or re.fullmatch(r"P-[0-9]+", request.parcel_id) is None
    ):
        raise ToolUnavailable("Parcel status is unavailable.")
    parcel = parcels.get(request.parcel_id)
    if parcel is None or (parcel.tenant, parcel.account) != (
        access.tenant, access.account
    ):
        raise ToolUnavailable("Parcel status is unavailable.")
    return parcel.status


@dataclass(frozen=True)
class SendReply:
    command_id: str
    tenant: str
    account: str
    recipient: str
    body: str


@dataclass(frozen=True)
class Approval:
    action: SendReply
    reviewer: str
    expires_at: datetime


class ApprovalRequired(Exception):
    """Sending requires a current approval over this exact payload."""


def send_approved(
    action: SendReply,
    *,
    approval: Approval | None,
    reviewers: frozenset[str],
    now: datetime,
    submit: Callable[[SendReply], str],
) -> str:
    # The application loads the approval from its own trusted store.
    if (
        approval is None
        or approval.action != action
        or approval.reviewer not in reviewers
        or now >= approval.expires_at
    ):
        raise ApprovalRequired("A current approval is required for this reply.")
    return submit(action)


class DemoMailbox:
    """Process-local stand-in for a sender with durable idempotency."""

    def __init__(self) -> None:
        self._sent: dict[tuple[str, str], tuple[SendReply, str]] = {}
        self._lock = Lock()

    def submit(self, action: SendReply) -> str:
        key = (action.tenant, action.command_id)
        with self._lock:
            previous = self._sent.get(key)
            if previous is not None:
                sent_action, receipt = previous
                if sent_action != action:
                    raise ValueError("Command ID is already bound to a reply.")
                return receipt
            receipt = f"receipt-{len(self._sent) + 1}"
            self._sent[key] = (action, receipt)
            return receipt
