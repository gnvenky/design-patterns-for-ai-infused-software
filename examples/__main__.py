"""Run all pattern demos or select one by name."""

import argparse
from dataclasses import asdict, is_dataclass
from datetime import datetime, timedelta, timezone
import json

from .actions import (
    Approval, DemoMailbox, Parcel, SendReply, ToolRequest, call_tool,
    send_approved,
)
from .context import (
    Access, CitedAnswer, Policy, PreferenceStore, Ticket, grounded_answer,
    parse_ticket, retrieve,
)
from .quality import EvalCase, Review, improve, release_gate
from .workflows import (
    Draft, Finish, coordinate_workers, investigate, route, run_chain,
    run_parallel,
)


ACCESS = Access("harbor", "customer-7", frozenset({"public", "parcel:read"}))
NOW = datetime(2026, 1, 12, 9, tzinfo=timezone.utc)
POLICIES = (
    Policy("delivery-v3", "harbor", "public", "Delivery investigation",
           "Support can investigate a missing parcel after a delivery scan."),
    Policy("delivery-v2", "harbor", "public", "Delivery investigation",
           "Wait three days after the scan.", current=False),
    Policy("delivery-staff", "harbor", "staff", "Delivery investigation",
           "Internal carrier escalation instructions."),
)
PARCELS = {
    "P-8": Parcel("P-8", "harbor", "customer-7", "lobby scan"),
    "P-9": Parcel("P-9", "harbor", "customer-7", "in transit"),
    "P-99": Parcel("P-99", "harbor", "customer-99", "delivered"),
}
ACTION = SendReply(
    "reply-41", "harbor", "customer-7", "reader@example.com",
    "The carrier recorded a lobby scan. We can investigate the missing parcel.",
)


def demo_rag():
    question = "How does a delivery investigation work?"
    evidence = retrieve(question, ACCESS, POLICIES)
    # Deterministic stand-in for a model that cites its supporting passage.
    return grounded_answer(
        question, evidence,
        lambda _, docs: CitedAnswer(docs[0].excerpt, (docs[0].evidence_id,)),
    )


def demo_structured_output():
    return parse_ticket({"intent": "delivery", "order_id": "O-1842"})


def demo_memory():
    store = PreferenceStore()
    store.remember_confirmed(ACCESS, "tone", "concise", NOW + timedelta(days=30))
    return {"preference": store.recall(ACCESS, "tone", NOW)}


def demo_routing():
    return route(
        Ticket("delivery", None),
        {
            "policy": lambda _: "policy workflow",
            "delivery": lambda _: "delivery workflow",
            "unclear": lambda _: "ask for the order reference",
        },
    )


def demo_chaining():
    return run_chain(
        "O-1842",
        lookup=lambda order_id: "lobby scan" if order_id == "O-1842" else None,
        draft=lambda status: Draft(status, f"The carrier recorded a {status}."),
    )


def demo_parallel():
    return run_parallel({
        "order": lambda: "O-1842 has two parcels",
        "policy": lambda: "Open a delivery investigation",
    })


def demo_workers():
    return coordinate_workers(
        ["parcel_history", "policy"],  # A model can propose this list.
        {
            "parcel_history": lambda: "P-8 lobby scan, P-9 in transit",
            "policy": lambda: "Open a delivery investigation",
            "prior_cases": lambda: "No open cases for this order",
        },
    )


def demo_tool():
    return call_tool(ToolRequest("get_parcel_status", "P-8"), ACCESS, PARCELS)


def demo_agent():
    def next_step(observations, remaining_seconds):
        if not observations:
            return ToolRequest("get_parcel_status", "P-8")
        if len(observations) == 1 and observations[0].status == "lobby scan":
            return ToolRequest("get_parcel_status", "P-9")
        return Finish()

    return investigate(
        next_step,
        lambda request, remaining: call_tool(request, ACCESS, PARCELS),
        lambda observations: {o.request.parcel_id for o in observations}
        == {"P-8", "P-9"},
    )


def demo_revision():
    # Illustrative text check. A real evaluator uses evidence and a rubric.
    def evaluate(draft):
        if "replacement" in draft.lower():
            return Review(False, ("Keep the draft to the confirmed scan.",))
        return Review(True, ())

    return improve(
        "Your replacement ships today.",
        evaluate,
        lambda draft, feedback: "The carrier recorded a lobby scan.",
    )


def demo_approval():
    mailbox = DemoMailbox()
    approval = Approval(ACTION, "support-lead", NOW + timedelta(minutes=15))
    options = {
        "approval": approval,
        "reviewers": frozenset({"support-lead"}),
        "now": NOW,
        "submit": mailbox.submit,
    }
    return {
        "send": send_approved(ACTION, **options),
        "retry": send_approved(ACTION, **options),
    }


def demo_gate():
    cases = [
        EvalCase("delivery", "O-1842 is missing", "delivery"),
        EvalCase("ambiguous", "What happened?", "clarify", critical=True),
    ]
    return release_gate(
        cases,
        baseline=lambda request: "delivery",
        candidate=lambda request: "delivery" if "O-" in request else "clarify",
    )


DEMOS = {
    "rag": demo_rag,
    "structured-output": demo_structured_output,
    "memory": demo_memory,
    "routing": demo_routing,
    "chaining": demo_chaining,
    "parallel": demo_parallel,
    "workers": demo_workers,
    "tool": demo_tool,
    "agent": demo_agent,
    "revision": demo_revision,
    "approval": demo_approval,
    "eval-gate": demo_gate,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pattern", nargs="?", choices=tuple(DEMOS))
    args = parser.parse_args()
    selected = {args.pattern: DEMOS[args.pattern]} if args.pattern else DEMOS
    results = {}
    for name, demo in selected.items():
        result = demo()
        results[name] = asdict(result) if is_dataclass(result) else result
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
