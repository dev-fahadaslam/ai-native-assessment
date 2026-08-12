# Code Review — AI-Generated Implementation

## The submitted code

```js
app.post('/conversation/:id/summary', async (req, res) => {
  const conversation = await db.conversations.findOne({
    id: req.params.id
  });

  const result = await openai.chat.completions.create({
    model: 'gpt-4',
    messages: [{
      role: 'user',
      content:
        'Summarize this conversation and tell me what to do next: ' +
        conversation.messages.join('\n')
    }]
  });

  await db.conversations.update({
    id: req.params.id,
    summary: result.choices[0].message.content
  });

  res.send(result.choices[0].message.content);
});
```

This is what you get when an AI agent is given a one-line instruction — "add an endpoint that
summarizes a conversation" — and nothing else. It runs fine on a demo, with a valid ID and a
conversation that actually has messages. All three of those conditions are quietly doing a lot of
work that nobody checked.

## Findings

**Authorization.** There's no auth or ownership check anywhere in this handler. Anyone who can
guess or enumerate a conversation ID can generate, and read back, a summary of a customer
conversation that isn't theirs. This is the most serious problem here and it's the first thing I'd
block a PR on — not a nice-to-have, a data breach.

**Input validation.** `req.params.id` goes straight into a DB lookup with no format check at all.
And `conversation` never gets checked for `null` before `.messages.join(...)` runs, so a bad ID
crashes the process with an unhandled `TypeError` instead of returning a `404`.

**Output validation.** The prompt asks the model to "summarize and tell me what to do next" as
free-form prose, then stores `result.choices[0].message.content` — plain text — directly as
`summary`. There's no structured output, no schema, nothing to parse. This actually fails
requirement #2 (issue/resolution/sentiment/follow-up as distinct fields) before it even gets to
validation, because nothing structured was ever asked for in the first place. There's nothing to
validate when nothing structured comes back.

**Reliability and error handling.** If the OpenAI call throws — a timeout, a rate limit, a bad key,
a network blip — the request just 500s. Per requirement #9, that means an AI failure blocks the
agent, which is exactly the failure mode the assignment calls out as unacceptable. There's no
try/catch anywhere in this handler.

**Architecture.** The LLM call runs synchronously on the request thread, so request latency is
bounded by however long the provider takes, which can be several seconds and effectively unbounded
if the provider is degraded. At any real traffic volume this ties up server concurrency for the
whole duration of every summary.

**Data privacy.** `conversation.messages.join('\n')` ships the entire raw transcript to OpenAI with
zero thought given to what might be in it — PII, payment details a customer pasted, whatever. That
might turn out to be fine for the product, but nothing here shows it was actually a decision. No
comment, no config flag, no redaction step, nothing suggesting anyone thought about it.

**Data integrity.** `db.conversations.update(...)` just overwrites `summary` directly. There's no
status, no version, no approval step, no record of who changed what. Requirements #4 (review/edit
before approval), #5 (visible only once approved), and #10 (audit trail) are all impossible to
satisfy with this schema, because there's exactly one mutable field and no history behind it.

**Maintainability.** DB access, prompt construction, the provider call, and the response are all
crammed into one route handler. There's no service layer, so none of this can be unit tested
without mocking Express's `req`/`res` or standing up a real HTTP server, and it can't be reused
from, say, a background job without copy-pasting the whole thing.

**Observability.** Nothing gets logged. No record that a generation happened, how long it took, or
whether it worked. If summaries silently stopped appearing in production, there'd be nothing in the
logs to explain why.

**Testing.** There isn't any, and the design actively resists adding it — testing this handler
means mocking the DB, the OpenAI SDK, and Express's req/res all in the same test. That's exactly
the kind of coupling that leads to a codebase with no tests at all.

**Scalability.** Nothing stops one client from hammering this endpoint and running up the LLM bill,
and there's no deduplication — calling it twice on the same conversation just makes two paid calls
and silently overwrites whichever result came back last.

## What I'd ask the AI agent to change

I wouldn't accept a patch to this file. I'd reject the PR outright, with something close to this:

> This has no authorization check, which is the blocker on its own — anyone can read or generate
> summaries for conversations they don't own. Past that: the LLM is being asked for prose, not
> structured output, so there's nothing to validate before it becomes fact; there's no error
> handling, so a provider failure 500s instead of degrading gracefully (see requirement #9); and
> there's no review or approval step, so raw, unvalidated AI text becomes `summary` immediately,
> which conflicts directly with requirements #4/#5/#10. Rather than patch this file, build the
> feature against the service-layer design in `conversations/ai/service.py` and the endpoint design
> in `conversations/views.py` — auth via `IsConversationParticipant`, structured output through a
> `SummaryOutput` schema, and a `pending → generating → ready_for_review → approved` flow backed by
> an append-only audit log. Resubmit against that shape.

## The corrected implementation

Instead of patching the snippet line by line, this repository is the fix. Every problem above maps
to a specific decision made somewhere in this codebase:

| Finding | Fix, and where |
|---|---|
| No auth/ownership check | `IsConversationParticipant` object-level permission on every endpoint — `conversations/permissions.py`, `conversations/views.py` |
| No input validation | `get_object_or_404` (404 instead of a crash on a bad ID); DRF serializers reject malformed bodies with `400` |
| No structured output / nothing to validate | `SummaryOutput` Pydantic schema, `extra="forbid"`, cross-field `followUpRequired`/`followUpAction` rule — `conversations/ai/schemas.py` |
| No error handling; failures block the request | Generation is enqueued (`202` immediately), never runs on the request thread; `generate_summary_for_conversation()` never raises for AI-layer failures — `conversations/ai/service.py`, `conversations/tasks.py` |
| Blocking synchronous LLM call | Celery task wrapper (eager today, real broker in prod, zero call-site changes) — `conversations/tasks.py` |
| Unaware data-privacy posture | Explicitly documented in [02-architecture.md](02-architecture.md#handling-sensitivecustomer-data); mock client sends nothing anywhere today |
| No review/approval/audit trail | `pending → generating → ready_for_review → approved` state machine + append-only `SummaryAuditLog` — `conversations/models.py`, `conversations/views.py::ApproveSummaryView` |
| No separation of concerns | Service layer (`ai/service.py`) is framework-agnostic and unit-testable without HTTP or Celery involved |
| No logging | Structured log lines on every attempt/outcome — `conversations/ai/service.py` |
| No tests | 15 automated tests covering success, invalid-output, transient-error, auth, and business-rule paths — `conversations/tests/` |
| No rate limiting / dedup | Out of scope for this slice, but noted: DRF throttling classes would slot in at the view level; dedup is a natural extension of the existing `status` check (reject a second `POST` while `status in (pending, generating)`) |

I didn't try to salvage the original snippet because there wasn't much worth keeping. None of its
defects are fixable with a small patch — there's no reasonable way to bolt a review/approval
workflow and an audit trail onto that handler without it turning into more or less this
implementation anyway.
