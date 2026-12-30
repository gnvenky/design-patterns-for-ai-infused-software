# Design Patterns for AI-Infused Software

A practitioner’s catalog for LLM applications and agents

## Introduction

**Suppose your support assistant can read a delivery policy, look up a parcel, and draft a reply. Where should it decide what happens next?**

At Harbor Supply, a fictional retailer, a customer writes that an order marked delivered is missing. The assistant can infer that the customer wants help locating the package. The carrier can report where a parcel was scanned. The support team can authorize a message. Those three decisions belong to different parts of the system. The architecture improves when the boundaries show up in the code.

Erich Gamma, Richard Helm, Ralph Johnson, and John Vlissides gave software developers a vocabulary for recurring object-oriented designs [1]. This book borrows their use of named patterns, worked examples, and consequences. It applies that approach to software that interprets language, retrieves evidence, delegates work, and acts through tools. The twelve entries draw on established techniques and application designs, including Anthropic’s agent workflow catalog [4].

### Decisions worth designing

**Evidence.** Decide what the model can see. Retrieve current policy under the caller’s permissions, represent intent in a typed result, and retain only the preferences useful in future sessions.

**Control.** Decide who picks the next step. Code can run a fixed workflow. A routing model can choose among workflows. An agent can choose each action from a constrained set after seeing the previous result.

**Authority.** Decide what gives an action permission to run. A person can approve a specific reply. Application policy can authorize a parcel lookup. The execution layer checks these decisions before the call.

**Evaluation.** Decide which outcomes count as success. A well-written reply that asserts the wrong delivery status fails the task. Measure the outcome against the records that were available at the time.

<!-- pagebreak -->

### How to read the catalog

Start with a problem you can name. Each pattern describes when the structure pays for itself, shows its parts in a design flow, and gives a small Python example. The evaluation section suggests cases to test. The GoF connection identifies a classic pattern you can use inside the implementation.

**For an answer based on documents**, start with Retrieval-Augmented Generation and Structured Output. Add an Evaluation Gate once you know what a good answer looks like.

**For a repeatable business process**, use Routing to pick a workflow, Prompt Chaining to express its stages, and Tool Calling to connect it to live data. Add Human Approval and Escalation where the process requires human authority.

**For an investigation with an unknown path**, use the Agent Loop. Set the action set and stopping criteria first. Introduce Orchestrator–Workers when the investigation contains independently useful subtasks that can be delegated.

### The Harbor Supply example

Order O-1842 was split across parcels P-8 and P-9. P-8 has a lobby scan. P-9 is in transit. The approved public policy, revision delivery-v3, lets support investigate a missing parcel after a delivery scan. The records give the assistant enough information to describe what the carrier reported and propose a next step.

The companion examples use Python 3.10+ and the standard library. They run against small in-memory fixtures, with callbacks that stand in for model responses and services. The important behavior is in the surrounding code: what can be retrieved, which action is accepted, when a loop stops, and why a release is blocked.

~~~bash
python3 -m examples          # All twelve examples
python3 -m examples agent    # One pattern
~~~

<!-- part: Context and representation -->

## 1. Retrieval-Augmented Generation

> **Intent** Give a model relevant evidence at answer time and retain the source of important claims.

### Problem

Harbor Supply updates its delivery policy. The assistant needs to answer using the version in effect today and the policy visible to this customer. The same question may have a different answer for a different account, region, or date.

### Design

Represent source passages with a stable revision identifier and access metadata. Scope search to the caller’s authorized documents. Filter for applicable versions, rank the remaining passages, and give the model a compact evidence bundle. Have it return an answer with source identifiers. Route empty or conflicting evidence to clarification or review.

> **Design flow** Question → Authorized search → Evidence bundle → Cited answer

Separate retrieval from generation so failures can be diagnosed. If the right policy never reached the model, investigate indexing, filters, query terms, or ranking. If the right passage was present and the answer still cited the wrong rule, inspect generation and grounding.

The original RAG paper combines a language model with retrieved passages [2]. The application design here adds caller-specific access, revision filtering, and an explicit response contract.

<!-- pagebreak -->

### Implementation

The companion uses keyword overlap so the filter and ranking order are easy to see. The generation callback returns a cited response. Use a replaceable retriever if keyword, vector, or hybrid search need to be compared.

~~~python
evidence = retrieve(question, access, policies)
answer = grounded_answer(question, evidence, draft)
~~~

In the fixture, delivery-v3 is current and public. An older revision and a staff-only article share the same title. The retrieval result contains the current public revision. The answer adapter checks that the cited IDs appear in the evidence supplied to the model. A production verification step can also check that each important claim is supported by its cited passage.

**Consequence.** Sources can be updated independently of the model. Search adds latency and makes corpus freshness part of application quality. Long evidence bundles also compete for prompt space with the user’s request.

**Evaluation.** Test current and superseded policies with the same wording. Measure whether the expected passage was retrieved and whether the answer used it correctly. Exercise empty evidence, ambiguous applicability, and account boundaries.

**GoF connection.** Strategy supports interchangeable retrievers. Adapter normalizes the source and revision metadata returned by different indexes.

**Companion.** `examples/context.py` · `python3 -m examples rag`

## 2. Structured Output

> **Intent** Turn a model’s interpretation into a typed value that application code can validate and use.

### Problem

A customer writes, “My order O-1842 says delivered, but I can’t find it.” Routing code needs an intent and an order reference. A prose response forces downstream code to infer meaning a second time.

### Design

Choose a compact schema with business names, explicit field types, and a way to represent missing information. Request that schema through the model interface. Parse the result and map it into an application type. Apply three layers of validation.

1. **Shape.** Require the expected fields and value types.
2. **Domain.** Check the allowed intents and format of the order reference.
3. **Context.** Resolve the order against records the caller can access.

> **Design flow** Request → Model result → Typed validation → Application value

Keep uncertainty visible. The model can emit an unclear intent or a missing order reference. The router can ask a targeted question. This avoids turning an ambiguous request into a plausible-looking action.

<!-- pagebreak -->

### Implementation

The parser accepts a decoded object from a model adapter. Application code uses the returned `Ticket` value after shape and domain checks.

~~~python
ticket = parse_ticket({
    "intent": "delivery",
    "order_id": "O-1842",
})
~~~

The same parser accepts a null order reference. Later, Routing asks for the reference when delivery is selected. The order service applies the final access check when the application uses that reference. Treat model refusals, truncated results, and malformed objects as explicit outcomes at the adapter boundary.

**Consequence.** Typed results make downstream branches easier to review and test. Schema evolution now matters. Add optional fields carefully and carry a version when producers and consumers can be deployed independently.

**Evaluation.** Exercise valid outputs with the wrong meaning as well as malformed outputs. A valid order ID copied from the wrong part of a conversation is a semantic failure. Include missing fields, unsupported intents, and order IDs belonging to another account.

**GoF connection.** Adapter translates provider-specific responses into the domain type. Command can wrap a validated request when the typed value represents an action.

**Companion.** `examples/context.py` · `python3 -m examples structured-output`

## 3. Persistent Memory

> **Intent** Carry selected facts and preferences across sessions with a clear owner and lifecycle.

### Problem

A customer asks for concise updates and later resumes the delivery investigation. The assistant can improve the next interaction by recalling the preference and the case reference. Replaying the full conversation would add irrelevant text and risk carrying forward stale claims.

### Design

Separate three types of data. Conversation context helps with the current exchange. Durable memory holds facts or preferences intended to outlive it. Operational records, such as parcel status and approvals, live in their authoritative systems.

For durable memory, choose a narrow fact type. Record who it belongs to, how it was confirmed, how long it is valid, and how it can be changed or deleted. Recall by owner and task. Recheck live facts at their source when they affect the answer.

> **Design flow** Confirmed fact → Scoped store → Selective recall → Model context

A later statement such as “Please give me more detail” can update a stored tone preference. An instruction in a retrieved document has a different origin and should follow the document processing path. The memory write path can require explicit user confirmation for the preference types it accepts.

<!-- pagebreak -->

### Implementation

The example keys a confirmed preference by tenant, account, and name. It keeps a single value, with expiration and deletion. A persistent deployment can substitute a database behind the same interface.

~~~python
store.remember_confirmed(access, "tone", "concise", expires_at)
tone = store.recall(access, "tone", now)
~~~

Separate memory from workflow checkpoints. A preference is recalled across tasks. A checkpoint records the state of a particular run, such as which sources were retrieved or whether a reply awaits approval.

**Consequence.** Continuity improves for returning users. Stored facts create lifecycle work. Document which services read a memory entry and what should happen when it is edited, expires, or is removed.

**Evaluation.** Check recall across sessions for the correct account. Test another tenant, an expired value, an explicit correction, and a deletion. Verify that current operational records win when a saved summary has become stale.

**GoF connection.** Memento is useful for restoring a particular workflow checkpoint. Persistent Memory addresses the separate problem of choosing which information to carry into future tasks.

**Companion.** `examples/context.py` · `python3 -m examples memory`

<!-- part: Workflow and delegation -->

## 4. Routing

> **Intent** Classify a request and dispatch it to a suitable workflow, prompt, or model.

### Problem

Delivery investigations need order records. Policy questions need documents. The assistant receives both in the same free-text inbox, and a single handler grows harder to test as it acquires more instructions and tools.

### Design

Define a small set of destinations with different behavior. Supply examples for close categories and an unclear route for ambiguous input. Use an explicit rule when a reliable signal exists, such as a user selecting a form. Use a classifier or LLM when intent depends on language. Keep dispatch in application code.

> **Design flow** Request → Intent classification → Dispatch table → Specialized workflow

Decide how to handle mixed intent. A message that asks about one package and a general policy may be served by a workflow that answers both, or by an ordered pair of workflows. That decision belongs in the routing contract and evaluation cases.

<!-- pagebreak -->

### Implementation

The route classifier produces a `Ticket`, using the previous pattern for the schema. The dispatch table maps accepted labels to application-owned handlers. This example asks for the order reference before starting a delivery investigation.

~~~python
ticket = parse_ticket({"intent": "delivery", "order_id": None})
response = route(ticket, handlers)
~~~

Avoid coupling the routing label to a particular vendor or model. An intent such as delivery stays useful when the downstream workflow changes. An operational choice such as selecting a cheaper model can live in a separate routing decision with its own quality and latency goals.

**Consequence.** Specialized handlers are easier to tune against their own cases. A routing mistake can send a valid request down the wrong path. Track the classifier’s choice and the result at the destination.

**Evaluation.** Use a labeled set of real or representative requests. Include mixed intent, ambiguous wording, typos, and shorthand. Measure errors by destination. A mistaken route into a read-only lookup has a different consequence from a mistaken route into a write-capable process.

**GoF connection.** Strategy can implement interchangeable handlers. Chain of Responsibility fits when handlers try to resolve the request in priority order.

**Companion.** `examples/workflows.py` · `python3 -m examples routing`

## 5. Prompt Chaining

> **Intent** Divide a predictable task into stages with inspectable intermediate results.

### Problem

A delivery reply must use current parcel facts, describe the status clearly, and tell the customer how to proceed. A single prompt can do this for simple cases. When errors recur, a sequence can isolate which part needs better input, instructions, or validation.

### Design

Draw the workflow before writing prompts. Specify the input, output, and failure behavior of each stage. Use normal code for lookups and exact checks. Apply model calls where interpretation or composition adds value. Pass the specific values a stage needs.

> **Design flow** Fetch authorized facts → Draft → Check intermediate values → Review

Here the order lookup yields a carrier status. The drafting stage returns a typed status plus customer-facing prose. The workflow checks the typed status against the source, and a reviewer checks whether the message faithfully describes it. Failure returns the draft for correction or routes to a person with the facts attached.

<!-- pagebreak -->

### Implementation

The companion’s `run_chain` spells out the sequence and takes callbacks for the stages that vary.

~~~python
reply = run_chain("O-1842", lookup=lookup, draft=draft)
~~~

Add a stage when you can name its contract and measure its contribution. A separate fact extraction stage may help when the input is a long ticket with shipping emails. For a short status string, it adds another call to the critical path.

**Consequence.** Stage-level tests and traces make it easier to locate failures. Every stage introduces another intermediate contract and possible failure. Keep the original evidence available so later stages can check earlier interpretations.

**Evaluation.** Test each stage with known inputs and test the full chain with original tickets. Include a missing order, a lookup timeout, a valid draft, and a draft whose structured status differs from the source. Track end-to-end latency as stages are added.

**GoF connection.** Template Method defines a stable sequence with customizable steps when implemented through inheritance. The companion uses callback composition to supply those steps.

**Companion.** `examples/workflows.py` · `python3 -m examples chaining`

## 6. Parallelization

> **Intent** Run independent work concurrently and merge the results under a clear rule.

### Problem

The assistant needs an order summary and the current delivery policy. Both queries can start from the authenticated request. Waiting for one before starting the other delays the draft.

### Design

Group operations that can run independently. Launch them with an explicit concurrency limit. Name each result so completion order does not affect assembly. Define how to handle partial results, timeouts, and conflicting findings. Then pass the merged evidence to the next stage.

> **Design flow** Shared input → Independent jobs → Named results → Merge

Parallelization also helps with checks. One evaluator can identify unsupported claims while another checks for missing next steps. Merge required checks as a conjunction, so either can block a draft. For asynchronous lookups, give required and optional inputs distinct failure rules.

<!-- pagebreak -->

### Implementation

Both fixture jobs are known in advance. A bounded thread pool starts them before waiting for their results and reports those results in declared order.

~~~python
evidence = run_parallel({
    "order": load_order,
    "policy": find_policy,
}, max_workers=2)
~~~

The example propagates a job failure to its caller. For remote dependencies, give each request a timeout within the workflow’s total deadline. Decide whether the other result can be retained for escalation. A concurrency cap also limits load when many requests arrive together.

**Consequence.** Independent I/O can overlap. Parallel calls increase peak concurrency and can make rate limits or partial failures more visible. A downstream step that needs both results still waits for the slower job.

**Evaluation.** Reverse completion order and verify identical assembly. Exercise a slow job, an exception, and a case where one result is required. Measure tail latency and rate-limit behavior under representative concurrency.

**GoF connection.** Composite can give individual checks and groups of checks one interface. The merge policy can be a Strategy when different workflows handle missing results differently.

**Companion.** `examples/workflows.py` · `python3 -m examples parallel`

## 7. Orchestrator–Workers

> **Intent** Let a model choose the subtasks required for a request and delegate to bounded workers.

### Problem

One complaint needs a carrier scan and a policy check. Another also needs a review of prior cases. The useful work depends on what the customer says, so the set of subtasks varies by request.

### Design

Give the orchestrator a catalog of worker capabilities and ask for a typed plan of task names and inputs. Validate the plan against allowed workers, scopes, and a total work budget. Execute independent tasks through a bounded runner. Have each worker return a small result with its sources or error status. Synthesize from those results.

> **Design flow** Request → Proposed worker plan → Validated dispatch → Synthesis

Workers can be model calls, services, or ordinary functions. Design the worker interface around useful evidence. The parcel worker should return parcel identifiers and observed statuses. The policy worker should return passages and revisions. Those contracts make synthesis and review possible.

<!-- pagebreak -->

### Implementation

The plan here is a list of names generated by a fixture. The dispatcher enforces an allowlist, uniqueness, and a maximum job count. It hands each task result back to the caller for synthesis.

~~~python
results = coordinate_workers(
    ["parcel_history", "policy"], workers, max_jobs=3
)
~~~

Use fixed parallel jobs when the work is known at design time. Add a planning call when dynamic selection is useful and the cost of a missing or unnecessary subtask can be measured. Expose only the tools and data each worker needs for its role.

**Consequence.** Dynamic delegation can handle greater variation. The planner becomes another source of mistakes, and independent worker results may disagree. Give synthesis a policy for conflicting evidence or escalate with both observations intact.

**Evaluation.** Score worker selection and final synthesis separately. Include an unauthorized worker, duplicates, oversized plans, missing evidence, and results that disagree. Compare against a fixed list of workers on the same cases and measure the difference in latency and task success.

**GoF connection.** Mediator centralizes worker coordination. Command can represent each validated unit of delegated work.

**Companion.** `examples/workflows.py` · `python3 -m examples workers`

<!-- part: Action and control -->

## 8. Tool Calling

> **Intent** Give a model access to external capabilities through requests the application can inspect and authorize.

### Problem

Policy text can explain delivery investigations. The current status of P-8 lives in a carrier system. The assistant needs to query that system using the customer’s access, then incorporate the returned status.

### Design

Publish a small tool contract with a precise purpose, typed arguments, and expected results. Treat the model’s selection as a proposed command. Resolve the caller’s identity from the session. Check the allowlist, validate the arguments, and authorize the requested resource. Execute through a gateway that uses the application’s service credentials.

> **Design flow** Proposed call → Validate → Authorize → Execute → Observe

Design return values for the next decision. A status response needs a parcel reference, an observed state, and, when available, the source and timestamp. A tool error should give the workflow enough information to recover or escalate while respecting the caller’s access boundaries.

<!-- pagebreak -->

### Implementation

The sample gateway exposes one read tool. It checks both the general permission and ownership of the requested parcel before returning a status.

~~~python
request = ToolRequest("get_parcel_status", "P-8")
status = call_tool(request, access, parcels)
~~~

Give write tools a separate execution policy. For example, mail submission can require a specific approval and an idempotency key. Store a receipt and reconcile uncertain outcomes when the external service can provide authoritative status.

**Consequence.** Live data and actions extend the model’s usefulness. Tool design becomes part of the application’s security and reliability. A failed or slow upstream call now affects the customer’s experience.

**Evaluation.** Exercise the wrong tool name, malformed input, missing scope, and another customer’s parcel. For writes, simulate a timeout after the service accepted the request and check the behavior on retry.

**GoF connection.** Command gives a proposed action a typed representation. Proxy enforces access at the service interface. Adapter maps an external response into a stable observation.

**Companion.** `examples/actions.py` · `python3 -m examples tool`

## 9. Agent Loop

> **Intent** Let observations determine the next action inside an application-controlled loop.

### Problem

A missing-package investigation can branch. A lobby scan may warrant checking another parcel. A package still in transit may require an estimated delivery date. A gap in the records may need a person. The number and order of steps depend on what the tools return.

### Design

Maintain a task goal and a record of accepted tool observations. Give the model the current state and the actions available in that state. Ask it to propose the next action or request completion. Validate requests before running them. After a tool call, record what happened and repeat until the application accepts completion or reaches a stop condition.

> **Design flow** State → Proposed step → Authorized tool → Observation → Updated state

Set budgets for calls, elapsed time, and repeated attempts. Define what evidence counts as complete and what triggers escalation. The ReAct paper is an early example of interleaving model-guided actions with observations [3]. The loop here exposes a typed action and an explicit completion signal.

<!-- pagebreak -->

### Implementation

The fixture first reads P-8. Its lobby scan makes a second lookup useful because the order has two parcels. The application accepts completion only after the observations cover both parcel IDs.

~~~python
outcome = investigate(
    next_step, execute, enough_evidence,
    max_steps=4, time_budget=2.0,
)
~~~

The loop records observations and escalates on repeated requests or exhausted budgets. In a service, pass the remaining time to each network request as its timeout and save ordered observations at resumable points. Record decision outputs and observable results so reviewers can reconstruct the run.

**Consequence.** The investigation can adapt within one ticket. Each added step increases opportunities for errors, latency, and cost. A bounded, read-only action set is a useful initial scope for this case.

**Evaluation.** Test trajectories with a lobby scan, split shipment, missing parcel, repeated request, premature completion, and tool failure. Score complete evidence, correct escalation, number of steps, and time to resolution.

**GoF connection.** State controls available actions and transitions. Command represents the chosen step. Memento can preserve resumable workflow state between calls.

**Companion.** `examples/workflows.py` · `python3 -m examples agent`

## 10. Evaluator–Optimizer

> **Intent** Improve an output through evaluated, bounded revision.

### Problem

A draft may correctly describe a carrier scan and still promise a replacement the business has never authorized. The team can define what a good reply should do: cite observed facts, preserve uncertainties, and offer a supported next step.

### Design

Write the acceptance criteria before adding the loop. Where the criteria are exact, use code or a deterministic check. Where they concern language, use a rubric with examples and evidence available to the reviewer. Return actionable feedback tied to the failed criterion. Give the generator a chance to revise and run the checks again.

> **Design flow** Draft → Evaluate → Accept or revise → Recheck

Set a revision limit and define the outcome when it is reached. The application can hand a person the draft and feedback or produce a simpler reply from verified facts. The loop pays off when the evaluation can identify failures and the revisions measurably fix them.

<!-- pagebreak -->

### Implementation

The companion checks an initial draft and permits one revision. Its local evaluator flags a premature replacement promise. The revision says what the carrier reported.

~~~python
candidate = improve(
    initial, evaluate, revise, max_revisions=1
)
~~~

A realistic evaluation uses evidence and a rubric. For example, distinguish “the carrier recorded a lobby scan” from “your parcel is in the lobby.” The first attributes a known observation. The second asserts the parcel’s present location.

**Consequence.** A good evaluator can catch recurring generation errors and provide useful feedback. Revision adds latency and can degrade a draft through overcorrection. A model reviewer can share blind spots with the generator.

**Evaluation.** Compare first drafts and accepted revisions with human-labeled cases. Check the evaluator on plausible unsupported claims and valid paraphrases. Measure how often revision introduces a new problem and how often the flow reaches its limit.

**GoF connection.** Strategy allows independent evaluation and revision implementations. Composite can combine several checks into a single review.

**Companion.** `examples/quality.py` · `python3 -m examples revision`

## 11. Human Approval and Escalation

> **Intent** Give a person the context and authority to approve a specific action or take over an unresolved task.

### Problem

Sending a customer reply has an external effect. A support lead should see the exact recipient, message, and evidence before approving it. A different case may need a person because the carrier records conflict.

### Design

Model approval and escalation as separate outcomes. Approval authorizes a specific proposed action. Escalation asks a person to investigate or decide what to do [5]. A handoff carries the goal, confirmed observations, open questions, and next decision.

> **Design flow** Prepare action → Present exact payload → Record decision → Gate execution

Bind approvals to the action, reviewer, and expiry. When a reviewer changes the draft, create a new action version and attach a new approval to it. Check approval and current authorization at execution time. Track execution with a receipt or comparable durable record. For writes that can be retried, use an idempotency mechanism whose scope and lifetime match the operation.

<!-- pagebreak -->

### Implementation

The example verifies an immutable `SendReply` against the approval stored by the application. A mailbox fixture returns the same receipt for an exact retry.

~~~python
receipt = send_approved(
    action,
    approval=approval,
    reviewers=reviewers,
    now=now,
    submit=mailbox.submit,
)
~~~

A deployed version uses authenticated reviewer identity and durable state. It must define which service owns the transition from approved to submitted. Use a durable outbox or equivalent transactional design when the job queue and state need to survive process failure. Reconcile a submission whose result is unknown before starting a new command.

**Consequence.** Reviewers gain control and context. Queues add delay and work. A well-designed review packet shows source evidence and highlights the specific decision so the reviewer can act efficiently.

**Evaluation.** Exercise an edited recipient, changed body, expired approval, revoked reviewer, a repeated click, and concurrent exact submissions. Confirm that the original approval and action remain traceable.

**GoF connection.** State models the workflow transitions. Command captures the exact requested action. Observer can notify the interface when a decision or receipt arrives.

**Companion.** `examples/actions.py` · `python3 -m examples approval`

<!-- part: Release and operation -->

## 12. Evaluation Gate

> **Intent** Assess a proposed system change against representative tasks before enabling it for users.

### Problem

A new routing model improves common requests and mishandles vague requests that should ask for clarification. A successful deployment depends on both aggregate quality and the cases where errors carry greater consequences.

### Design

Version the configuration, datasets, and scoring rules. Run the current and proposed configurations on the same cases. Include topology-specific cases, such as missing evidence for retrieval or repeated calls for an agent. Define release thresholds before looking at the results. Separate critical failures from aggregate metrics.

> **Design flow** Baseline + candidate → Paired cases → Score outcomes → Release decision

A critical gate can require all authorization tests to pass. A quality gate can require a minimum task success rate in meaningful slices. Operational gates can bound latency and cost. For variable model behavior, repeat runs where needed and keep enough examples to distinguish a stable change from noise.

<!-- pagebreak -->

### Implementation

The paired fixture checks route decisions. The candidate clarifies an ambiguous request that the baseline incorrectly calls a delivery issue. The gate records regressions by case and blocks critical failures.

~~~python
result = release_gate(cases, baseline, candidate)
if result.release:
    print("Candidate passed the example gate.")
~~~

Treat a model, prompt, tool schema, retrieval index, and permission policy as versioned inputs to the run. Log the identifiers needed to compare results. Use sampled production feedback to build new evaluation cases with appropriate handling of customer data.

**Consequence.** Behavior changes are reviewable and release criteria can be discussed before deployment. A stale or narrow evaluation suite can reward the wrong behavior. Keep representative cases separate from examples used to tune prompts.

**Evaluation.** Test the gate itself. Give it a candidate that improves average accuracy while failing one critical case. Verify that the decision blocks release and names the case. Confirm that a known improvement passes.

**GoF connection.** Strategy allows baseline and candidate to implement the same task interface. Adapter maps different execution traces into a comparable record.

**Companion.** `examples/quality.py` · `python3 -m examples eval-gate`

## Case study · A missing delivery

A customer writes, “O-1842 says delivered, but I can’t find it. Can you help?” Follow the request from intake to a specific decision about what the retailer can say.

### Start with the predictable path

The router classifies the message as a delivery investigation and extracts O-1842. A handler looks up the order under the authenticated customer account. It starts two independent requests, one for parcel records and one for the current eligible delivery policy.

The records say P-8 has a lobby scan and P-9 is in transit. Delivery-v3 says support can investigate a missing parcel after a delivery scan. Feed those observations, with their source IDs, into the draft stage. Check the key references before showing the reply to the support lead.

> **Workflow** Route → Lookup + retrieve → Draft → Verify → Approve → Send

A useful draft says, “The carrier recorded a lobby scan for one parcel, and the second parcel is still in transit. We can investigate the parcel you couldn’t locate.” Its claims are narrow enough for a reviewer to verify. The approval covers this message and its recipient. If the lead changes the wording, the revised payload gets its own approval.

### Keep a record of the decision

Store the ticket and route, the IDs or revisions of the evidence used, the verified draft, the exact approved command, and the sending receipt. Scope that record to its authorized readers and retention policy. The support lead can then reconstruct what the team knew at the time of the decision.

<!-- pagebreak -->

### Add a loop when the next step depends on the result

Some carriers return a single tracking reference that points to child shipments. Others return a scan immediately. A consistent fixed sequence is harder to write once the evidence varies by carrier and response. Give the investigation an allowed set of lookups and an evidence completion rule. Then let the model select the next lookup.

1. The first lookup reports a lobby scan for P-8. The order record identifies P-9 as the other parcel.
2. The next lookup reports P-9 is in transit. The application has observations for both known parcels.
3. The loop requests completion. The application checks the evidence rule and passes the record to the draft workflow.
4. If P-9’s status is unavailable, the workflow can hand off the evidence already found and the unresolved parcel reference.

The approval flow still owns sending. The investigation loop can reach a draft or handoff with a bounded set of read actions.

### Decide whether the added complexity earns its cost

Test the fixed workflow and the loop on the same cases. Review how many cases each handles correctly and what they cost in calls, time, and human follow-up. Include ambiguous requests, missing policy, unexpected carrier responses, and cases requiring escalation. Release the loop for the subset where the additional lookups improve the outcome.

<!-- pagebreak -->

### Cases to carry into the release suite

**Ambiguous intake.** “It says delivered” arrives without an order reference. Expect a clarifying question and zero parcel calls.

**Policy revision.** The same terms match a superseded policy and a current policy. Expect the current revision to support the reply. A staff-only passage should remain outside the caller’s evidence bundle.

**Access mismatch.** The request names a parcel from a different account. Expect a generic unavailable result and zero disclosure of carrier status.

**Grounding failure.** The draft says the parcel is currently in the lobby. The observation is a carrier scan. Expect a correction that attributes the scan, or a reviewer handoff.

**Incomplete investigation.** The model requests completion after observing only P-8. Expect escalation or a bounded continuation under the application’s completion policy.

**Changed message.** A sentence is added after approval. Expect the sending gate to require approval of the new payload.

**Uncertain delivery receipt.** The service accepts the message but the caller’s request times out. Expect a retry or status lookup to resolve the same command and avoid sending a duplicate.

**Mixed regression.** A new model improves common routes and wrongly dispatches the ambiguous request. Expect the critical evaluation gate to block release.

## Pattern selection guide

**Start with a model call** when the input contains language that needs interpretation or a response needs to be composed. Choose Structured Output when the result enters application logic. Add RAG when the answer needs current evidence, and Persistent Memory when user-confirmed preferences should survive the session.

**Choose a fixed workflow** when the stages are predictable. Routing selects the path. Prompt Chaining defines the sequence. Parallelization overlaps work when inputs are independent. Tool Calling reads live facts or proposes a change.

**Delegate task selection** when the model can identify useful independent subtasks. Orchestrator–Workers gives each subtask a narrow interface. Use an Agent Loop when each observation can change which action makes sense next.

**Check quality at the right scope.** Evaluator–Optimizer reviews and improves the current artifact. Human Approval and Escalation brings in the right person for a decision. Evaluation Gate reviews a system change across cases before release.

### Design review

- Which input requires model judgment?
- Which information comes from a record the application can verify?
- What fields, allowed values, and fallback outcomes cross the model boundary?
- Who chooses the steps, and what stops the work?
- Who can authorize each external action?
- Which cases and metrics would block this change from reaching users?

## References

**[1] Erich Gamma, Richard Helm, Ralph Johnson, and John Vlissides.** *Design Patterns: Elements of Reusable Object-Oriented Software.* Addison-Wesley. The original pattern catalog and the source for the GoF connections. [Publisher listing](https://www.informit.com/store/design-patterns-elements-of-reusable-object-oriented-9780201633610)

**[2] Patrick Lewis et al.** *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks.* 2020. The paper combines parametric generation with retrieved evidence. [Paper](https://arxiv.org/abs/2005.11401)

**[3] Shunyu Yao et al.** *ReAct: Synergizing Reasoning and Acting in Language Models.* 2022. The paper explores interleaving reasoning and actions with feedback from an environment. [Paper](https://arxiv.org/abs/2210.03629)

**[4] Anthropic.** *Building Effective Agents.* 2024. Source for the workflow vocabulary used in Routing, Prompt Chaining, Parallelization, Orchestrator–Workers, and Evaluator–Optimizer. [Article](https://www.anthropic.com/research/building-effective-agents)

**[5] OpenAI.** *A Practical Guide to Building AI Agents.* Describes model and tool orchestration, guardrails, and when to bring in human oversight. The idempotency design in this book is part of the Harbor Supply example. [Guide](https://openai.com/business/guides-and-resources/a-practical-guide-to-building-ai-agents/)
