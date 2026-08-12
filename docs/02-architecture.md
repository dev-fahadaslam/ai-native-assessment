# Architecture — AI Conversation Summary & Follow-Up System

## System overview

```mermaid
flowchart LR
    Agent[Web Agent Panel] -- REST + WS --> API[Django / DRF API]
    Mobile[Mobile App] -- REST (read-only) --> API
    API -- enqueue --> Queue[(Celery + broker)]
    Queue --> Worker[Celery worker]
    Worker -- prompt --> LLM[LLM Client\n(Mock now / OpenAI later)]
    LLM -- structured JSON --> Worker
    Worker -- validate + persist --> DB[(Postgres/SQLite)]
    Worker -- publish event --> Channels[Django Channels\n(design-only, see below)]
    Channels -- WS push --> Agent
    DB --> API
```

The vertical slice implements most of this diagram, but not all of it. `Queue`/`Worker` don't run
as genuinely separate processes here — Celery runs in eager/in-process mode (more on that below).
`Channels` is design-only too: the code has a `publish_summary_event()` seam instead of a real
consumer. Both are deliberate scope cuts given the time-box, and both interfaces are shaped so that
swapping in the real thing later is a one-file change, not a rewrite.

---

## Backend

### API design

Four endpoints, all scoped under a conversation:

| Method | Path | Requirement | Notes |
|---|---|---|---|
| `POST` | `/api/conversations/{id}/summary/` | #1 | Enqueues generation, returns `202` immediately |
| `GET` | `/api/conversations/{id}/summary/` | #7 (polling fallback) | Current status + content + audit log |
| `PATCH` | `/api/conversations/{id}/summary/` | #4 | Agent edits AI output before approval |
| `POST` | `/api/conversations/{id}/summary/approve/` | #4, #5, #6 | Approves, snapshots final version, creates follow-up task |

A few decisions here are worth explaining rather than just listing:

Generation is a `POST` that returns `202`, not a synchronous `200`. The assignment's example path
is `POST /conversations/:id/summary`, and I kept that as the literal route, but treated it as "kick
off generation," not "hand back the summary." Requirement #9 (failures shouldn't block the agent)
and #7 (near-real-time) both point the same direction: this can't run on the request thread.

Approve is its own endpoint rather than a status flag you'd set through `PATCH`. Approval has side
effects — a follow-up task might get created, the record becomes immutable, and it needs its own
audit action — so it gets its own authorization check too. Folding it into the edit endpoint would
leave the audit log ambiguous about whether a given row was an edit or a sign-off.

And `final_summary` is a computed property (the edited version if one exists, otherwise the AI
version), not a separate column. There's exactly one place in the code that decides what the "real"
summary is right now, and it stays that way.

Full request/response contracts and code live in `conversations/views.py`, `conversations/urls.py`,
and `conversations/serializers.py`.

### Data model

```mermaid
erDiagram
    Conversation ||--o{ ConversationMessage : has
    Conversation ||--|| ConversationSummary : has
    ConversationSummary ||--o{ SummaryAuditLog : "append-only history"
    ConversationSummary ||--o{ FollowUpTask : "creates on approval"
    User ||--o| UserProfile : "role"
    Conversation }o--|| User : "assigned agent"
```

`ConversationSummary` only holds current state — `status`, `ai_summary`, `edited_summary`,
`approved_by`/`approved_at`. It's meant to be mutable. There's one row per conversation, and
answering "what should the agent see right now" shouldn't mean reconstructing state from a log.

`SummaryAuditLog` is append-only, and it's really the actual answer to requirement #10 (the audit
trail showing the AI version, the agent's changes, who approved it, and when). Every transition —
`ai_generated`, `agent_edited`, `approved`, `generation_failed` — writes one row with a full JSON
snapshot rather than a diff. Snapshots are cheap to store and trivial to render, and a diff-based
log would still need the snapshots to reconstruct anything anyway.

`ConversationMessage` is a real related table, not a JSON blob sitting on `Conversation`. That
matches how a real contact-center transcript would actually be stored (append-only, queryable,
ordered), and it's what the AI service reads when it builds a transcript.

`ai_model_version` and `prompt_version` get stored per summary, not just in a config file
somewhere. If a prompt regression turns up later, every summary affected by it is one query away.

Full model code is in `conversations/models.py`.

### AI/LLM integration

This gets its own section further down — see [AI Layer](#ai-layer). It's the part of the
assignment that gets the closest scrutiny, so it felt wrong to squeeze it into a bullet here.

### Background processing

`POST .../summary/` writes `status=pending` synchronously, then calls
`generate_summary_task.delay(conversation_id)` (`conversations/tasks.py`). The task itself is a
thin wrapper — look up the conversation, call the service, hand back its status. All the actual
logic lives in the service (`conversations/ai/service.py`), so it's testable without any Celery
machinery involved.

`CELERY_TASK_ALWAYS_EAGER=True` by default, so the task runs synchronously in-process and the repo
needs no broker or worker to run or test. Turn that off and point `CELERY_BROKER_URL` at a real
broker (Redis, in the reference config) for genuine async execution — no application code changes.

### Retry / failure strategy

There are two different failure classes here, and they get handled differently.

The first is a transient provider error — timeout, rate limit, a 5xx — raised as
`LLMTransientError`. For this slice it's retried once, in-process, inside
`generate_summary_for_conversation()`. That's a deliberately simple choice, easy to test. In
production I'd move this retry to the Celery task level instead (`autoretry_for=
(LLMTransientError,)`, exponential backoff with jitter, three attempts max), so a worker isn't
sitting in a tight retry loop and the retries actually show up in Celery's own monitoring.

The second is invalid or malformed structured output, raised as `SummaryOutputValidationError`.
That also gets retried once, with the same prompt (a real implementation would use a repair
reprompt instead — "your last response failed validation because X, try again"). If it's still bad
after that, it's not treated as transient and isn't retried further. A model that can't follow the
schema twice on the same input isn't likely to get it right on a third identical try.

Both paths land in the same place: `status=failed`, a readable `generation_error`, and a
`generation_failed` audit row. The function itself never raises, which is what requirement #9 is
actually asking for. Anything outside these two failure classes — a database write failing, say —
is left to propagate normally, so it surfaces through Celery's own failure handling instead of
getting quietly swallowed by error-handling code that was never meant to catch infrastructure bugs.

### WebSocket/event handling

This part is design only — it isn't implemented in this slice (see
[Implementation scope](../README.md#implementation-scope-and-assumptions) in the README for why).

The plan is Django Channels, with one group per conversation (`conversation.{id}`). The web panel
would subscribe when it opens a conversation and drop the subscription on navigating away, so
fan-out stays scoped to whoever's actually looking at that conversation rather than broadcasting
everywhere.

Auth on connect matters just as much as auth on the REST endpoints: the consumer would run the same
`IsConversationParticipant` check at `connect()` time, reusing the existing permission class rather
than reimplementing the rule, and reject the connection if the caller isn't the assigned agent or a
supervisor.

The message schema is small: `{"event_type": "summary.ready_for_review" |
"summary.generation_failed" | "summary.approved", "payload": {...}}` — the same three event types
`conversations/events.py::publish_summary_event()` already emits.

And there's always a fallback: the panel can call `GET .../summary/` to reconcile state after a
missed event (a reconnect, a backgrounded tab). WebSocket is a latency optimization here, not the
source of truth.

Swapping the current seam for a real consumer is genuinely a one-file change — the body of
`publish_summary_event()` becomes a `channel_layer.group_send(...)` call, and nothing that calls it
needs to change.

### Authentication and authorization

This reuses the product's existing auth — the assumption being Django's built-in `User` plus a
`UserProfile.role` field standing in for whatever the real RBAC system looks like. Authorization is
object-level, not just "are you logged in": `IsConversationParticipant`
(`conversations/permissions.py`) requires the requester to be either the conversation's assigned
agent or a supervisor. That check runs on every endpoint, `GET` included, since a conversation (and
its summary) is customer data other agents shouldn't be able to browse just because they're logged
in.

### Audit history

This is covered above under [Data model](#data-model) (`SummaryAuditLog`), but it's worth
restating on its own since it's literally requirement #10. The log answers, for any summary: what
did the AI originally say, what did the agent change it to, who approved the final version, and
when — as a queryable, immutable sequence, not something you'd have to infer from `updated_at`
timestamps.

### Observability/logging

`conversations/ai/service.py` logs every generation attempt — `conversation_id`, `attempt`,
`latency_ms`, outcome — at `INFO` for success and `WARNING`/`ERROR` for retries and final failure.
`conversations/views.py` logs whether a follow-up task got created on approval. In production I'd
add a counter metric per outcome (`ai_summary_generated_total`, `ai_summary_failed_total`) so a
failure-rate regression can trigger an alert (see CS-110/CS-111 in
[01-jira-breakdown.md](01-jira-breakdown.md)), a histogram on `latency_ms` to catch provider
slowdowns before they turn into timeouts, and request-id propagation from the API layer through to
the Celery task, so a single conversation's whole generation trace is one grep away.

---

## Web Agent Panel

Not implemented as code in this submission (see the scope decision in the README) — this is
behavior only.

| State (`ConversationSummary.status`) | Panel shows |
|---|---|
| *(no summary row yet)* | "Generate summary" button |
| `pending` / `generating` | Spinner + "Generating summary…" (non-blocking — agent can still close the conversation) |
| `ready_for_review` | Editable form pre-filled with AI output; Approve button enabled |
| `failed` | Error banner with `generation_error`; "Retry" button (re-`POST`s) |
| `approved` | Read-only final summary; edit controls disabled; shows `approved_by`/`approved_at` |

Editing is a full-content edit — the same shape as the AI output, via
`SummaryContentSerializer` — not a per-field patch. The fields are linked to each other (
`followUpAction` only means anything alongside `followUpRequired`), so letting someone edit them
independently risks saving an inconsistent halfway state.

Real-time updates work by subscribing to the conversation's WebSocket group on open; each event
either re-fetches or merges the pushed payload into local state. If the socket isn't available —
unsupported network, a reconnect race — the panel falls back to polling `GET .../summary/` every
few seconds while status is `pending`/`generating`. The UI is never solely dependent on the socket.

Failure states are explicit rather than silent on purpose. A `failed` status is its own visual
state with a retry button, specifically so requirement #9's guarantee (failures don't block the
agent) is something the agent can actually *see*, not just something that happens to be true in the
backend. An agent staring at nothing, assuming it's "still working," is how you get a support
ticket.

---

## Mobile App

Mobile is read-only here by design — it doesn't edit or approve anything, which matches what the
requirement actually asks for ("allow an agent to view the approved summary," nothing more).

The implementation reuses the existing mobile API gateway pattern and the same
`GET /conversations/{id}/summary/` endpoint the web panel already uses, so there's no
mobile-specific backend work. The client only renders a summary section on the conversation-detail
screen once `status == "approved"` — anything still `ready_for_review`, `failed`, or `pending` is
an agent-review concern, not something a mobile viewer (who might not even be the assigned agent)
needs to see.

One optional, not-required enhancement: a push notification when a summary the viewing agent cares
about gets approved, riding on whatever push infrastructure the app already has. That's just a
lightweight consumer of the same `summary.approved` event described under
[WebSocket/event handling](#websocketevent-handling), not a separate pipeline.

---

## AI Layer

### What information is sent to the LLM

Just the conversation transcript (`sender: text` lines, built by
`conversations/ai/service.py::_build_transcript()`), plus a fixed system prompt
(`conversations/ai/prompts.py`). What's deliberately left out: any customer PII beyond what's
already sitting in the transcript text itself (no separate profile or account data gets attached),
internal agent notes, or anything from another conversation. See
[Handling sensitive/customer data](#handling-sensitivecustomer-data) below for what a production
system would need to add on top of this.

### Expected structured output

Exactly the shape given in the assignment brief, enforced by `conversations/ai/schemas.py`'s
`SummaryOutput` (Pydantic, `extra="forbid"`):

```json
{
  "summary": "string",
  "issue": "string",
  "resolution": "string",
  "sentiment": "positive | neutral | negative",
  "followUpRequired": true,
  "followUpAction": "string or null"
}
```

There's one extra rule that doesn't show up in the flat JSON shape: `followUpAction` has to be
non-null exactly when `followUpRequired` is true. That's enforced in
`SummaryOutput.model_post_init`, and mirrored in `SummaryContentSerializer.validate()` so an agent's
edit is held to the same rule the AI output is.

### Validation

There are three layers, checked in order. First, is it even valid JSON —
`SummaryOutput.model_validate_json` catches malformed output right here. Second, does it match the
schema — types, `sentiment` restricted to its enum, `extra="forbid"` so an LLM that decides to add
an extra field gets rejected instead of silently accepted. Third, the cross-field rule above.

Any failure at any of those layers raises `SummaryOutputValidationError`, which the service catches
(see [Retry/failure strategy](#retry--failure-strategy)). Raw model text is never written to the
database or handed back to a client without going through the validator first — this is probably
the single biggest fix relative to the bad implementation reviewed in
[04-code-review.md](04-code-review.md).

### Prompt/version management

`conversations/ai/prompts.py::PROMPT_VERSION` (currently `"v1"`) gets stored on every
`ConversationSummary` row it produces. Bumping the prompt is a one-line change plus a version bump,
and it never quietly changes the meaning of `prompt_version` on summaries that already exist — so
if a prompt regression turns up, you can trace it back to exactly the rows generated under the old
version. A real deployment would keep prompt history in version control (which it already is, as a
plain Python file) and could add an admin-visible changelog if prompt iteration ever got frequent
enough to need one.

### Hallucination mitigation

The system prompt tells the model explicitly to summarize only what's in the transcript, and to
leave ambiguous details out rather than guess (`conversations/ai/prompts.py::SYSTEM_PROMPT`).
Structured output with a strict schema also limits how a hallucination can actually manifest — the
model can't invent a new field, and `sentiment` is locked to three values.

But the real mitigation here isn't the prompt, it's the approval gate. Every summary needs a human
review before it's visible in customer history (requirements #4/#5), and that's the actual control
— which is also why the audit trail (#10) matters, since it makes clear which parts of a visible
summary are AI-original versus agent-corrected.

A production system would probably also add `temperature=0` (or close to it) for determinism, and
maybe a citation-style check — does every noun phrase in `summary` actually appear in the
transcript — as a pre-review flag. Not a blocker, just a "look at this one a bit more carefully"
signal for the agent.

### Handling sensitive/customer data

Transcripts can contain PII — names, account numbers, whatever a customer happened to type.
Sending that to a third-party LLM provider is honestly the biggest privacy decision in this whole
feature, and it's a product/legal call, not just an engineering one (flagged as human-only in
[05-human-vs-ai.md](05-human-vs-ai.md)).

A real production posture would need: a provider with a data-processing agreement guaranteeing no
training on submitted data; probably a pre-send redaction pass for high-risk patterns like card
numbers or SSNs, since the summary only needs to reference *that* an issue occurred, not repeat the
sensitive value itself; and the product's existing data-retention policy applied to `ai_summary`/
`edited_summary` once they're customer data under requirement #5, deletable and exportable under
the same rules as the rest of the conversation.

Worth being honest about: the mock client in this submission sends nothing anywhere — it's a local
heuristic, no network call at all. That means the privacy risk right now is effectively zero, and
it needs re-evaluating the moment a real provider actually gets wired in.

### What happens when the LLM returns invalid output

Covered above under [Validation](#validation) and [Retry/failure strategy](#retry--failure-strategy):
one retry, then `status=failed`, a `generation_error`, an audit row, and the agent stays unblocked
— never an unhandled exception. `test_invalid_ai_output_fails_gracefully_without_raising` in the
test suite exercises this directly.
