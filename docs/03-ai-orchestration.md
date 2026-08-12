# AI-Orchestrated Development Workflow

## Pipeline

```
Jira Epic (CS-100)
   │
   ▼
Technical decomposition (this document + 01-jira-breakdown.md)
   — a human breaks the epic into stories/tasks, freezes the contracts
     (schemas, endpoints, file boundaries) BEFORE any agent starts, and
     marks each ticket AI-agent-safe or human-only
   │
   ▼
AI development agent (Claude Code / Cursor / Copilot)
   — given a scoped prompt (the two examples below): one Jira ticket, one
     branch, an explicit file allowlist, the conventions to follow, and a
     Definition of Done
   │
   ▼
Implementation + tests, written by the same agent in the same task
   — "write the code" and "write the tests" never get split across two
     agents; if an agent can't write a passing test for its own change, it
     probably doesn't understand the requirement well enough to ship it
   │
   ▼
Self-check: the agent runs the test suite and linter itself, iterates until green
   — a PR never goes up with a known-failing test; if the agent can't get
     to green after a couple of tries, it reports back what's blocking it
     instead of opening a red PR anyway
   │
   ▼
PR opened, linked to the Jira ticket, description covers what changed,
what was deliberately left out, and how it was tested
   │
   ▼
AI review pass — a second, independent agent invocation checking the diff
against the original prompt's constraints: did it stay in scope, does it
match conventions, anything obviously wrong on security or correctness
   │
   ▼
Human review — the only stage that can actually approve a merge (see
05-human-vs-ai.md) — checking that this matches the architecture decision,
not just that it "looks clean," and that the AI review's findings got
resolved rather than just acknowledged
   │
   ▼
Merge → Jira ticket moves to Done, the ticket links the merge commit/PR,
and anything found in review that's out of scope becomes its own new
ticket instead of scope creep on this one
```

The two steps most teams end up skipping are freezing the contract before an agent starts, and
treating AI review as its own pass before a human ever looks at the diff. Those are also the two
things that make it safe to run several agents on this at once (see
[06-multi-agent-coordination.md](06-multi-agent-coordination.md)) — an agent working from a frozen
schema and a file allowlist can't really diverge architecturally from a sibling agent on a
different ticket, because neither of them is deciding architecture. That decision already happened
during decomposition.

---

## Example 1 — CS-102: AI summary generation service

This is the riskiest ticket in the epic — it's the piece that gets scrutinized hardest under
"AI/LLM Engineering" in the assignment's own rubric — so the prompt below is the tighter of the
two.

```
TASK: CS-102 — AI conversation summary generation service

CONTEXT
This is a Django project. The `conversations` app has models already migrated:
Conversation, ConversationMessage, ConversationSummary, SummaryAuditLog, FollowUpTask
(see conversations/models.py — read it before writing anything).

Product requirement: when called, generate a structured AI summary of a
conversation's messages (issue, resolution, sentiment, follow-up need), validate
it, and persist it. If the AI call or its output is invalid, the conversation
must NOT be blocked — this is a hard product requirement, not a nice-to-have.

SCOPE — create ONLY these files:
  conversations/ai/__init__.py       (empty)
  conversations/ai/schemas.py        (Pydantic contract for the structured output)
  conversations/ai/prompts.py        (system prompt + versioned prompt builder)
  conversations/ai/client.py         (LLMClient ABC + MockLLMClient + OpenAILLMClient stub)
  conversations/ai/service.py        (orchestration: call client, validate, persist, audit)
  conversations/tests/test_ai_service.py

Do NOT touch: conversations/models.py, conversations/views.py, conversations/urls.py,
any file outside conversations/ai/ and conversations/tests/. If you believe a model
change is needed, STOP and report why instead of editing models.py yourself.

ARCHITECTURE CONSTRAINTS
- Do not call any LLM provider SDK directly from anywhere outside client.py.
  Define an abstract LLMClient with a `generate(system_prompt, user_prompt) -> str`
  method. Ship a MockLLMClient as the DEFAULT (read from a Django setting
  AI_LLM_CLIENT, a dotted class path, resolved via
  django.utils.module_loading.import_string) — do not call a real paid API.
- The structured output contract is exactly:
  { "summary": str, "issue": str, "resolution": str,
    "sentiment": "positive"|"neutral"|"negative",
    "followUpRequired": bool, "followUpAction": str | null }
  followUpAction must be non-null IF AND ONLY IF followUpRequired is true —
  enforce this as a real validation rule, not a comment.
- Raw LLM text must never be written to the database or returned to a caller
  without passing through the schema validator first.
- The service function must have this signature and MUST NOT raise for
  LLM-related failures (invalid output, provider timeout/error) — on such a
  failure it must instead set ConversationSummary.status="failed" and
  ConversationSummary.generation_error to a human-readable message, and write
  a SummaryAuditLog row with action="generation_failed":
      def generate_summary_for_conversation(conversation) -> ConversationSummary
  Non-AI errors (e.g. a DB write failure) should propagate normally — do not
  add a bare except Exception anywhere in this service.
- On success: set status="ready_for_review", store ai_summary, ai_model_version,
  prompt_version, write a SummaryAuditLog row with action="ai_generated" and
  a snapshot of the summary content.
- Retry policy: on a transient provider error OR invalid output, retry once
  (same input), then give up gracefully as above. Do not retry more than once
  in-process — we're deliberately keeping this simple; note in a comment that
  production would move transient-error retry to the Celery task level.

CONVENTIONS
- Match the existing code style: type hints on function signatures, Google-style
  docstrings only where the WHY isn't obvious from the code, black-formatted
  (line-length 100), no commented-out code, no TODOs without a linked ticket.
- Use the project's logger pattern: `logging.getLogger("conversations.<module>")`.

TESTING (required, not optional)
Write pytest-django tests covering:
  1. Successful generation → status=ready_for_review, valid ai_summary, audit
     row created.
  2. LLM returns malformed JSON → status=failed, generation_error set, NO
     exception raised, audit row with action="generation_failed" created.
  3. LLM client raises a transient error → same graceful-failure outcome.
  4. followUpRequired=true with followUpAction=null in a hypothetical output
     is rejected by the schema (unit test the schema directly).
Use test doubles (subclass LLMClient) for the failure-injection tests — do not
add failure-simulation flags to MockLLMClient beyond what's needed for the
transient-error settings-driven demo path already implied by an
AI_SIMULATE_FAILURE setting if one already exists in settings.py (check first).

SECURITY / PRIVACY
- Do not log full transcript content at INFO level (conversation_id + outcome +
  latency only). Truncate any raw LLM output included in WARNING/ERROR logs to
  ~200 chars.
- Do not add any real API key handling, network calls, or new third-party
  dependencies beyond pydantic (already a dependency).

DEFINITION OF DONE
- [ ] All 4 required tests pass, plus any edge cases you think are necessary
- [ ] `flake8 conversations` and `black --check conversations` both pass
- [ ] No files outside the SCOPE list were modified
- [ ] PR description states clearly: what this does NOT handle yet
      (Celery wiring, the API endpoint, WebSocket events — those are separate
      tickets: CS-103, CS-104, CS-107)
```

What this is actually controlling: scope (the file allowlist plus "stop and report" instead of
quietly expanding), architecture (the LLMClient abstraction and the "never call a provider SDK
outside client.py" rule specifically close off the shortcut the bad reviewed implementation took —
see [04-code-review.md](04-code-review.md)), conventions (style and the logging pattern), testing
(four named cases, not a vague "add tests"), error handling (the never-raise contract, spelled out
with the exact field names it needs to touch), security (log redaction), and a Definition of Done
that's mechanically checkable rather than a vibe.

---

## Example 2 — CS-106: approval endpoint + audit trail + follow-up task

```
TASK: CS-106 — Approve summary endpoint, audit trail, auto follow-up task

CONTEXT
CS-104/CS-105 already exist: POST/GET/PATCH on
/api/conversations/{id}/summary/ (conversations/views.py::SummaryView).
ConversationSummary, SummaryAuditLog, FollowUpTask models exist
(conversations/models.py). conversations/permissions.py has
IsConversationParticipant (object-level: assigned agent or supervisor).
conversations/events.py has publish_summary_event() — call it, do not
reimplement it or add a real WebSocket consumer (that's a separate ticket,
CS-107 — out of scope here).

SCOPE — you may edit:
  conversations/views.py       (add ApproveSummaryView only — do not modify
                                 SummaryView's existing methods)
  conversations/urls.py        (add one route)
  conversations/serializers.py (add FollowUpTaskSerializer only, if not present)
  conversations/tests/test_api.py (add tests; do not delete or weaken existing ones)

Do not touch conversations/models.py, conversations/permissions.py,
conversations/ai/*, or conversations/events.py's internals — call
publish_summary_event(conversation_id=..., event_type=..., payload=...) as-is.

ENDPOINT CONTRACT
POST /api/conversations/{id}/summary/approve/
- Auth: IsAuthenticated + IsConversationParticipant (same pattern as
  SummaryView — subclass the same ConversationScopedView base, do not
  duplicate the permission-check logic).
- Business rules (return 409 with a clear `detail` message, not a generic
  error, for each):
    * summary.status == "approved" already → 409 "already approved"
    * summary.status != "ready_for_review" (i.e. pending/generating/failed)
      → 409, message must name the current status
- On success:
    * status → "approved"
    * approved_by = request.user (NEVER take this from the request body —
      that would let an agent forge another agent's approval)
    * approved_at = timezone.now()
    * "final_summary" (edited_summary if present, else ai_summary) is what
      gets snapshotted into the SummaryAuditLog row (action="approved"),
      NOT the raw ai_summary — the whole point of approval is that the
      agent-reviewed version is what's authoritative.
    * IF final_summary["followUpRequired"] is true: create a FollowUpTask
      (auto_created=True, description=final_summary["followUpAction"]).
      If it's false, do not create one — do not skip this check "to be safe."
    * Call publish_summary_event(event_type="summary.approved", ...)
    * Response includes the created follow_up_task (or null) so the panel
      doesn't need a second request to know one was made.

CONVENTIONS
Match SummaryView's existing structure exactly: subclass ConversationScopedView,
use get_object_or_404 + self.check_object_permissions (see how SummaryView.get
already does this), return DRF Response objects with explicit status codes
imported from rest_framework.status.

TESTING (required)
  1. Full flow: generate → approve → follow_up_task created when
     followUpRequired=true, absent when false.
  2. A supervisor (not the assigned agent) can approve.
  3. An unrelated agent (not assigned, not a supervisor) gets 403.
  4. Approving twice → second call returns 409.
  5. Approving a "pending"/"failed" summary → 409.
  6. Audit log after approval contains exactly one "approved" action row,
     and its snapshot matches final_summary, not ai_summary, when an edit
     was made first.

SECURITY
- approved_by must come from request.user, not request.data — write a test
  that POSTs an approved_by field in the body and asserts it's ignored.
- Do not weaken IsConversationParticipant or add a bypass for "internal"
  calls — there are none in this system.

DEFINITION OF DONE
- [ ] All 6 required tests pass; full existing test suite still passes
- [ ] flake8 + black clean
- [ ] Only the files in SCOPE were touched
- [ ] PR description explains the 409-vs-403 distinction you implemented
      (403 = wrong person, 409 = right person but wrong state) so the
      reviewer doesn't have to reverse-engineer it from the diff
```

What this one controls: scope again (the allowlist, plus an explicit "don't touch" list for the
modules this ticket shouldn't be redesigning), architecture (reuse the existing permission/base
class instead of inventing a second style), conventions (mirror the sibling view so the codebase
doesn't end up with two different shapes for near-identical endpoints), testing (six named cases,
including the security-relevant "can't forge approved_by" one), error handling (the specific 409
vs. 403 split, spelled out so the agent isn't left guessing), security (that forged-approval test
isn't optional), and Definition of Done.

---

## Why the prompts look like this

Both share the same shape on purpose — context, then scope, then architecture constraints, then
conventions, then required tests, then security, then Definition of Done. That's not a style
preference. It's just the list of things that, if left unsaid, an agent will decide on its own —
sometimes reasonably, sometimes not. Tell an agent to "add an approve endpoint" with no file
allowlist and it'll happily also refactor `SummaryView` "while it's in there." Give it no named
test cases and it'll write tests that prove the happy path works, then call it done. Don't mention
that `approved_by` has to come from `request.user`, and it's roughly a coin flip whether it trusts
a client-supplied value instead, because nothing told it that's a security bug rather than a
convenience.

None of this is about being clever with the prompt. It's about not leaving the decisions that
actually matter — scope, security invariants, what counts as finished — implicit and hoping the
agent guesses the same thing you would have.
