# Design Patterns for AI-Infused Software

A GoF-inspired pattern catalog for software that uses language models to interpret requests, retrieve evidence, and propose actions. The book follows a fictional support assistant from intake to an approved customer reply.

- [PDF reading edition](output/pdf/design-patterns-for-ai-infused-software.pdf)
- [Editable Markdown manuscript](design-patterns-for-ai-infused-software.md)

## Run the examples

Run from the repository root with Python 3.10 or later. The examples use standard-library code, in-memory records, and deterministic model callbacks.

~~~bash
python3 -m examples
python3 -m examples agent
python3 -m examples --help
~~~

| Chapter | CLI example | Implementation |
| --- | --- | --- |
| 1. Retrieval-Augmented Generation | `rag` | [context.py](examples/context.py) |
| 2. Structured Output | `structured-output` | [context.py](examples/context.py) |
| 3. Persistent Memory | `memory` | [context.py](examples/context.py) |
| 4. Routing | `routing` | [workflows.py](examples/workflows.py) |
| 5. Prompt Chaining | `chaining` | [workflows.py](examples/workflows.py) |
| 6. Parallelization | `parallel` | [workflows.py](examples/workflows.py) |
| 7. Orchestrator–Workers | `workers` | [workflows.py](examples/workflows.py) |
| 8. Tool Calling | `tool` | [actions.py](examples/actions.py) |
| 9. Agent Loop | `agent` | [workflows.py](examples/workflows.py) |
| 10. Evaluator–Optimizer | `revision` | [quality.py](examples/quality.py) |
| 11. Human Approval and Escalation | `approval` | [actions.py](examples/actions.py) |
| 12. Evaluation Gate | `eval-gate` | [quality.py](examples/quality.py) |

[examples/__main__.py](examples/__main__.py) contains the fixtures and calls used in the runnable demos. The [case study](design-patterns-for-ai-infused-software.md#case-study--a-missing-delivery) shows how the patterns fit in one workflow. Start with `agent` to see the loop gather two parcel observations. Run `approval` to see an exact retry return the original receipt.
