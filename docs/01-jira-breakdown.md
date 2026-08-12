# Jira Breakdown — AI Conversation Summary & Follow-Up System

## How I approached the Epic

The requirement came in as ten bullet points describing what the finished feature should do, not
as engineering tasks. Before writing a single ticket I spent some time just reading it as a state
machine: a conversation summary moves through `pending → generating → ready_for_review →
approved`, with a `failed` branch, and three different things consume that state (the web panel,
mobile, and the follow-up task system). Once I had that picture, a few things fell out naturally.

First, several of the ten bullets aren't separate features at all. "Stored with the conversation"
(#3) and "audit trail" (#10) are really both just properties of one data model decision, so they
became one ticket instead of two.

Second, the pieces that can be built and reviewed independently are pretty clear once you look at
it this way: backend generation/storage, the approval workflow, real-time delivery, and each client
surface all have their own contract. None of them actually has to wait for another to *finish* —
just for the contract between them to be agreed on.

Third, not every ticket is safe to hand to an agent without a human deciding something first. I've
flagged that per-ticket below as "AI-agent-safe" — the reasoning behind that split is in
[05-human-vs-ai.md](05-human-vs-ai.md).

One assumption running through all of this: the product already has auth/RBAC, WebSocket infra,
and a mobile API gateway (the assignment says as much in its background section), so these tickets
extend that plumbing, they don't build it from scratch.

---

## Epic: CS-100 — AI Conversation Summary & Follow-Up System

**Goal:** when an agent closes a conversation, generate a structured AI summary, let the agent
review/edit/approve it, keep an immutable audit trail, auto-create follow-up tasks when needed, and
surface the approved summary on the web panel (in real time) and on mobile.

**Success metrics:** 95%+ of closed conversations get a summary within 30s. Failed generations
(after retry) stay under 2%. Every approved summary has a complete audit trail — AI version, edits,
approver, timestamp. And no conversation should ever get stuck closing because of an AI failure.

**Out of scope for now** (deferred on purpose, not just forgotten): editing a summary after it's
approved (that needs its own re-approval flow), summarizing conversations that are still in
progress, multi-language summaries, and a bulk-approval view for supervisors.

**Dependency graph:**

```
CS-101 (data model)
   └─▶ CS-102 (AI service + mock client)
          └─▶ CS-103 (Celery task + retry)
                 └─▶ CS-104 (generate endpoint)
                        └─▶ CS-105 (get/edit endpoints)
                               └─▶ CS-106 (approve endpoint + follow-up task)
                                      ├─▶ CS-107 (WebSocket delivery)
                                      │      └─▶ CS-108 (web panel UI)
                                      └─▶ CS-109 (mobile: expose approved summary)
CS-110 (observability) — cross-cutting, built alongside CS-102/103/104/106, not bolted on after
CS-111 (rollout) — depends on CS-104 through CS-109
```

---

### CS-101 — Data model & audit trail schema

**Type:** Technical task &nbsp;·&nbsp; **AI-agent-safe:** yes — narrow, mechanical, easy to review as a diff

Create the `Conversation`, `ConversationMessage`, `ConversationSummary`, `SummaryAuditLog`, and
`FollowUpTask` models as described in [02-architecture.md](02-architecture.md#data-model).
`SummaryAuditLog` is append-only and is really the answer to requirement #10 — `ConversationSummary`
itself only needs to know the current state, not the history.

**Acceptance criteria:**
- A new conversation with messages gets a `ConversationSummary` defaulted to `status=pending`, no
  AI content yet.
- Every transition (`ai_generated`, `agent_edited`, `approved`, `generation_failed`) writes a
  `SummaryAuditLog` row with actor, snapshot, and timestamp. The app never updates or deletes those
  rows.
- Migrations run cleanly on both SQLite (the default) and Postgres (set `DATABASE_URL`).

**Subtasks:** models + migrations, admin registration (mostly so support can eyeball state during
debugging), model-level tests for `final_summary` and the default statuses.

**Testing:** unit tests only — no API involved at this stage.

---

### CS-102 — AI summary generation service

**Type:** Story &nbsp;·&nbsp; **AI-agent-safe:** partially — the implementation, yes; the schema/prompt
contract needs a human decision first (see prompt #1 in [03-ai-orchestration.md](03-ai-orchestration.md))

Covers requirements #1 and #2. Needs a `SummaryOutput` pydantic contract, a versioned prompt
template, an `LLMClient` abstraction (mocked by default), and a
`generate_summary_for_conversation()` function that calls the client, validates what comes back,
and persists success or failure — and crucially never raises just because the AI layer had a bad
day (requirement #9).

**Acceptance criteria:**
- A successful generation leaves `ConversationSummary.ai_summary` matching the `SummaryOutput`
  schema and `status=ready_for_review`.
- If the LLM returns malformed/incomplete JSON, retry once; if it's still bad, set `status=failed`
  with a readable `generation_error` — and don't throw.
- Same graceful handling applies to a transient provider error (timeout, 5xx).
- `followUpRequired=true` should never leave `followUpAction` empty — enforce that in the schema,
  not just by convention.

**Subtasks:** `ai/schemas.py` (the pydantic contract), `ai/prompts.py` (versioned template),
`ai/client.py` (`LLMClient` ABC, `MockLLMClient`, an `OpenAILLMClient` stub), `ai/service.py`
(the actual orchestration — retry, persistence, audit, event call).

**Testing:** success path, invalid-output path, transient-error path, and follow-up keyword
detection. All four are automated in `conversations/tests/test_ai_service.py`.

---

### CS-103 — Background task wiring

**Type:** Technical task &nbsp;·&nbsp; **AI-agent-safe:** yes

Wraps CS-102's service in a Celery task so generation doesn't run on the request thread — the
"near real time" panel experience (#7) depends on the HTTP response coming back fast, not on the
AI call being fast. `CELERY_TASK_ALWAYS_EAGER=True` by default, so no broker is needed to run or
test this; flip that setting and point at Redis for real async behavior in production.

**Acceptance criteria:** calling `.delay()` either enqueues the task or (in eager mode) runs it
immediately, without blocking the caller past the DB write that sets `status=pending`.

**Testing:** covered indirectly through CS-104's API tests, since eager mode runs the task inline
during those. No separate task test beyond a smoke check that `.delay()` doesn't blow up.

---

### CS-104 — `POST /conversations/{id}/summary` — trigger generation

**Type:** Story &nbsp;·&nbsp; **AI-agent-safe:** yes, once CS-102/103's contracts are locked in (see prompt #1)

The API side of requirement #1. Restricted to the assigned agent or a supervisor (object-level
permission — the assignment says auth/RBAC already exists). Returns `202` right away with the
current status; never waits around for the AI call to succeed or fail (#9).

**Acceptance criteria:**
- No auth → `401`. Wrong agent → `403`.
- Success → `202`, with the resulting status in the body (`ready_for_review` once the task
  finishes).
- Calling this again on a conversation that already has an approved summary is fine — regenerating
  isn't blocked here. CS-106 is what blocks *editing* an approved summary, which is the actual rule
  requirement #4 cares about.

**Testing:** auth, permission, and the full status transition.

---

### CS-105 — `GET` / `PATCH /conversations/{id}/summary` — review & edit

**Type:** Story &nbsp;·&nbsp; **AI-agent-safe:** yes

Covers requirement #4 (review/edit before approval) and doubles as the polling fallback for #7.
The `PATCH` body has to match the same shape as the AI output (`SummaryContentSerializer`), so an
edited summary is held to the same structural rules as a generated one.

**Acceptance criteria:**
- `GET` returns `404` if there's no summary yet, otherwise the current state plus the nested audit
  log.
- `PATCH` on an already-`approved` summary → `409` — approved summaries need to stay final for
  requirement #10 to mean anything.
- `PATCH` with `followUpRequired=true` and `followUpAction=null` → `400`.
- Every successful `PATCH` adds an `agent_edited` audit row with the actor and the new content.

**Testing:** the edit-after-approval rejection, the follow-up validation rejection, and that the
audit row actually gets written.

---

### CS-106 — `POST /conversations/{id}/summary/approve` — approval + follow-up task

**Type:** Story &nbsp;·&nbsp; **AI-agent-safe:** partially — implementation's fine for an agent, but what
counts as "follow-up worthy" is a product call a PM should confirm, not something the agent should
guess at

Covers approval (#4), visibility in history (#5 — `final_summary` prefers the edited version over
the raw AI one), auto-creating a `FollowUpTask` (#6), and the audit trail (#10: who approved what,
and when).

**Acceptance criteria:**
- Only a `ready_for_review` summary can be approved. Approving twice → `409`. Approving a `failed`
  or `pending` summary → `409` with a message that actually says why (there's nothing to approve
  yet).
- Approval audits and exposes `final_summary` (edited if there is one, otherwise the AI version) —
  never the raw, unreviewed AI output.
- `FollowUpTask.auto_created=True` gets created only if `final_summary.followUpRequired` is true.
- `approved_by`/`approved_at` come from the authenticated request, never from the request body —
  otherwise an agent could forge someone else's approval.
- Publishes a `summary.approved` event for CS-107 to consume.

**Testing:** `test_full_generate_edit_approve_flow_creates_follow_up_task`,
`test_supervisor_can_approve_any_conversation`, `test_cannot_approve_twice`.

---

### CS-107 — Real-time delivery to the web panel

**Type:** Technical task &nbsp;·&nbsp; **AI-agent-safe:** no for the design (Channels topology, group naming,
auth-on-connect all need a human call), yes for actually building the consumer once that's decided

Requirement #7. The full design is written up in
[02-architecture.md](02-architecture.md#websocketevent-handling): Django Channels, one group per
conversation. `publish_summary_event()` already exists as a seam in
`conversations/events.py`, so this ticket is "swap the log line for a real Channels `group_send`",
not a redesign.

**Acceptance criteria:** a panel subscribed to a conversation's group gets
`summary.ready_for_review` / `summary.generation_failed` / `summary.approved` within roughly a
second of the transition. A panel that missed an event (reconnect, tab was closed) can always
reconcile by calling `GET .../summary`.

**Note:** not implemented as code in this submission — design-only, an agreed scope cut given the
time-box. This ticket is what would pick it up next.

---

### CS-108 — Web Agent Panel: summary review UI

**Type:** Story (frontend) &nbsp;·&nbsp; **AI-agent-safe:** partially — scaffolding the components is fine,
the UX/state-machine decisions should get a human look

The panel-facing half of #4/#5/#7: a status indicator (`generating`/`ready_for_review`/`failed`/
`approved`), an editable form for the AI output, an approve button, and a retry option when
generation fails. Full state breakdown in
[02-architecture.md](02-architecture.md#web-agent-panel).

**Acceptance criteria:** every `ConversationSummary.status` maps to one clear UI state. `failed`
never looks like a hang — there's an explicit error and a retry button, not an infinite spinner.
Editing is disabled once approved.

**Testing:** component tests per status, plus one integration test against a mocked API for the
whole generate → edit → approve flow.

---

### CS-109 — Mobile: expose the approved summary

**Type:** Story (mobile) &nbsp;·&nbsp; **AI-agent-safe:** yes — read-only, small surface

Requirement #8. Mobile is read-only here, no editing or approving. Add a summary section to the
existing conversation-detail screen, backed by the same `GET /conversations/{id}/summary`
endpoint, shown only once `status=approved` (see
[02-architecture.md](02-architecture.md#mobile-app)).

**Acceptance criteria:** the summary section stays hidden for anything that isn't approved yet. No
new endpoint or mobile-specific backend work needed.

---

### CS-110 — Observability & logging (cross-cutting)

**Type:** Technical task, done alongside CS-102/103/104/106 rather than tacked on afterward &nbsp;·&nbsp;
**AI-agent-safe:** yes

Every generation attempt logs `conversation_id`, `attempt`, `latency_ms`, and the outcome (already
in `conversations/ai/service.py`), and every approval logs whether a follow-up task got created.
In production I'd also add a counter metric per outcome
(`ai_summary.generated|failed|approved`) and alert on a rising failure rate.

**Acceptance criteria:** a support engineer should be able to answer "why did this conversation's
summary fail?" from logs alone, without opening the codebase.

---

### CS-111 — Rollout

**Type:** Technical task &nbsp;·&nbsp; **AI-agent-safe:** no — rollout sequencing is a human call

Ship behind a feature flag (`ai_conversation_summary_enabled`), starting with one team. Order:
backend first (CS-101 through CS-106 — generation happens but nothing surfaces it yet), enable for
an internal test team, ship the panel and mobile pieces (CS-108/CS-109), widen the flag, then drop
it once things have been stable for a couple of weeks.

**Rollback plan:** turning the flag off just stops new generation — already-approved summaries
stay visible, since the read path doesn't depend on the flag and that data shouldn't disappear
mid-rollback.

**Gate before widening the rollout:** CS-110's failure-rate metric under 5% for 48 hours at the
current flag percentage.

---

## A note on ticket sizing for AI agents

Every ticket marked AI-agent-safe above is scoped to one or two files an agent can be told about
explicitly, has an acceptance criterion you could actually fail a test against (not "improve the
summary experience"), and doesn't ask the agent to make a judgment call about product behavior.
Those calls — what counts as follow-up-worthy, how Channels groups should be structured, the order
to roll things out in — get made by a human before the ticket is written, not improvised by the
agent halfway through.
