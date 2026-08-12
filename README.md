# AI Conversation Summary & Follow-Up — Technical Assignment Submission

This is my submission for the AI-Native Full-Stack / Development Lead assignment. I built it in
Python/Django (the assignment allows an equivalent stack if you can justify it) rather than the
suggested Node/TS one — see [Why Django](#why-django) below for why.

## Deliverables map

| # | Assignment deliverable | Where |
|---|---|---|
| 1 | Jira/task breakdown | [docs/01-jira-breakdown.md](docs/01-jira-breakdown.md) |
| 2 | Architecture explanation | [docs/02-architecture.md](docs/02-architecture.md) |
| 3 | AI orchestration workflow | [docs/03-ai-orchestration.md](docs/03-ai-orchestration.md) |
| 4 | Example AI-agent prompts (×2) | [docs/03-ai-orchestration.md](docs/03-ai-orchestration.md) |
| 5 | Source code for the vertical slice | `conversations/`, `config/` |
| 6 | Automated tests | `conversations/tests/` (15 tests) |
| 7 | Review of the poor AI-generated implementation | [docs/04-code-review.md](docs/04-code-review.md) |
| 8 | Human vs AI responsibility | [docs/05-human-vs-ai.md](docs/05-human-vs-ai.md) |
| 9 | Coordinating multiple AI coding agents | [docs/06-multi-agent-coordination.md](docs/06-multi-agent-coordination.md) |
| 10 | Use of AI | [docs/07-ai-usage-disclosure.md](docs/07-ai-usage-disclosure.md) |
| — | This README (how to run) | you're reading it |

The table above maps to the assignment's Section 9 checklist. Section by section, here's exactly
where every individual question the assignment actually asks gets answered:

### Section 2 — Take Ownership of the Requirement

All of this is in [docs/01-jira-breakdown.md](docs/01-jira-breakdown.md):
- **Epic** — "Epic: CS-100"
- **Stories/tasks** — CS-101 through CS-111
- **Subtasks** — the "Subtasks" line inside each ticket that has one
- **Dependencies** — the dependency graph near the top, plus each ticket's own "depends on" framing
- **Acceptance criteria** — the "Acceptance criteria" section in every ticket
- **Technical tasks** — the tickets explicitly typed "Technical task" (CS-101, CS-103, CS-107,
  CS-110, CS-111)
- **Testing requirements** — the "Testing" line in every ticket
- **Deployment/rollout considerations** — CS-111 ("Rollout")

### Section 3 — Architecture

All of this is in [docs/02-architecture.md](docs/02-architecture.md):
- **Backend** (API design, data model, AI/LLM integration, background processing,
  retry/failure strategy, WebSocket/event handling, auth & authz, audit history,
  observability/logging) — each is its own subheading under "Backend," in that order
- **Web Agent Panel** (status, AI summary, editing, approval, failure states, real-time updates) —
  the "Web Agent Panel" section
- **Mobile App** — the "Mobile App" section
- **AI Layer** (what's sent to the LLM, expected structured output, validation, prompt/version
  management, hallucination mitigation, sensitive-data handling, invalid-output handling) — each is
  its own subheading under "AI Layer," in that order

### Section 4 — AI-Orchestrated Development

Both in [docs/03-ai-orchestration.md](docs/03-ai-orchestration.md):
- **Example workflow** — "Pipeline"
- **Two example agent prompts**, each showing control over scope, architecture, conventions,
  file/module boundaries, testing, error handling, security, and Definition of Done — "Example 1 —
  CS-102" and "Example 2 — CS-106"

### Section 5 — Implement One Vertical Slice

The code itself, not a doc:
- **Accept/retrieve conversation content** — `conversations/views.py::SummaryView`
- **Send to an LLM abstraction** — `conversations/ai/client.py` (`LLMClient`)
- **Structured output** — `conversations/ai/schemas.py` (`SummaryOutput`)
- **Validate the response** — `conversations/ai/schemas.py::parse_summary_output`
- **Store the result** — `conversations/ai/service.py::generate_summary_for_conversation`
- **Handle AI failure gracefully** — same function, the retry-then-fail-gracefully path
- **Automated tests** — `conversations/tests/` (15 tests)

### Section 6 — Review the AI

All in [docs/04-code-review.md](docs/04-code-review.md):
- **The review itself**, across every category the assignment lists — "Findings"
- **What I'd ask the agent to change** — "What I'd ask the AI agent to change"
- **The rewrite** — "The corrected implementation" (points at this repo's actual code rather than
  patching the snippet — the doc explains why)

### Section 7 — Human vs AI Responsibility

[docs/05-human-vs-ai.md](docs/05-human-vs-ai.md) — one table covering every item the assignment
lists (architecture, Jira task creation, coding, DB migrations, testing, PR review, refactoring,
production deployment, infrastructure, security-sensitive changes, incident response), plus a
closing section on the general principle behind the split.

### Section 8 — Handling Multiple AI Agents

[docs/06-multi-agent-coordination.md](docs/06-multi-agent-coordination.md) — sections 1 through 6
work through the mechanism, and "Failure mode → mitigation, at a glance" at the bottom maps each
specific problem the assignment names (two agents on the same file, conflicting architecture,
duplicated work, broken interfaces, low-quality PRs, unrelated-code changes, tests that pass alone
but fail integrated) straight to the section that addresses it.

### Section 10 — Use of AI

[docs/07-ai-usage-disclosure.md](docs/07-ai-usage-disclosure.md) — each question gets its own
heading: which tools, what got delegated, what I decided myself, and a real example of the AI
getting something wrong plus how it was caught and fixed.

## Why Django

The assignment's preferred stack is Node.js/TypeScript, but it explicitly says an equivalent stack
is fine "if clearly explained." Django plus DRF gets you the same things this feature actually
needs — a mature ORM with real migrations (the data model and audit trail are the crux of this
feature), a batteries-included admin panel for poking at state while reviewing, Celery for
background work, and Pydantic for the LLM's structured-output contract — with a lot less
scaffolding than assembling the equivalent out of Express middleware by hand. The honest tradeoff
is that Node/TS would share one language with a React/React Native frontend, and Django doesn't.
Since the vertical slice here is backend-only (see
[Implementation scope and assumptions](#implementation-scope-and-assumptions)), that tradeoff
didn't really weigh against Django in practice.

## What's implemented vs. designed-only

Implemented as running, tested code: the full generate → review/edit → approve → auto-create
follow-up-task backend flow, with an append-only audit trail, object-level authorization, graceful
handling of AI failures, and background task execution.

Designed but not implemented as code (explicit scope calls, see
[Implementation scope and assumptions](#implementation-scope-and-assumptions)): the Web Agent Panel
UI, the mobile app UI, and the real-time WebSocket transport. There's a `publish_summary_event()`
seam in the code for that last one, and the full Django Channels design is written up in
[docs/02-architecture.md](docs/02-architecture.md#websocketevent-handling).

## Setup

Requires Python 3.11+.

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

python manage.py migrate
```

No database server, Redis, or API key needed — see
[Implementation scope and assumptions](#implementation-scope-and-assumptions) for why.

## Running the tests

```bash
source .venv/bin/activate
python -m pytest conversations/ -v
```

15 tests: the AI service's success/invalid-output/transient-error paths (none of which raise, per
requirement #9), audit trail creation on every transition, follow-up task auto-creation,
object-level authorization (401/403), and the business rules (can't approve twice, can't edit after
approval, can't set `followUpRequired` without an action).

Lint/format check, matching what CI would run:

```bash
flake8 conversations config manage.py
black --check --line-length 100 conversations config manage.py
```

## Running the server and trying the API

```bash
source .venv/bin/activate
python manage.py migrate
python manage.py runserver   # if 8000 is taken locally, e.g. `runserver 8001`
```

In a second terminal, seed one agent and one conversation with a couple of messages:

```bash
python manage.py shell -c "
from django.contrib.auth.models import User
from conversations.models import Conversation, ConversationMessage, UserProfile
from django.utils import timezone

agent, _ = User.objects.get_or_create(username='agent1')
agent.set_password('demo-pass-123')
agent.save()
UserProfile.objects.get_or_create(user=agent, defaults={'role': 'agent'})

conv = Conversation.objects.create(customer_id='cust-42', agent=agent)
ConversationMessage.objects.create(
    conversation=conv, sender='customer', sent_at=timezone.now(),
    text=\"I'd like to request a refund, this is unacceptable.\"
)
ConversationMessage.objects.create(
    conversation=conv, sender='agent', sent_at=timezone.now(),
    text='I understand — I have processed a refund for you.'
)
print('CONVERSATION_ID=', conv.id)
"
```

Then, using the printed `CONVERSATION_ID`:

```bash
CID=<paste-the-uuid-here>
AUTH="agent1:demo-pass-123"

# 1. Trigger generation (returns 202; runs synchronously in-process — see assumptions)
curl -u $AUTH -X POST http://localhost:8000/api/conversations/$CID/summary/ | python -m json.tool

# 2. Fetch current state
curl -u $AUTH http://localhost:8000/api/conversations/$CID/summary/ | python -m json.tool

# 3. Agent edits before approving
curl -u $AUTH -X PATCH http://localhost:8000/api/conversations/$CID/summary/ \
  -H "Content-Type: application/json" \
  -d '{
    "summary": "Customer requested a refund for a duplicate charge.",
    "issue": "Duplicate charge on customer'"'"'s card.",
    "resolution": "Refund processed during the call.",
    "sentiment": "negative",
    "followUpRequired": true,
    "followUpAction": "Confirm refund posted within 3 business days."
  }' | python -m json.tool

# 4. Approve — this also auto-creates a FollowUpTask because followUpRequired=true
curl -u $AUTH -X POST http://localhost:8000/api/conversations/$CID/summary/approve/ | python -m json.tool
```

You can see the full audit trail (AI version, edit, approval — requirement #10) in the admin at
`http://localhost:8000/admin/` (run `python manage.py createsuperuser` first) under **Conversation
summaries**.

## Implementation scope and assumptions

Written down here instead of spent on edge-case implementation, per the assignment's own advice to
make assumptions explicit rather than over-build:

- **No real LLM call.** `MockLLMClient` (`conversations/ai/client.py`) is the default, set via the
  `AI_LLM_CLIENT` setting, and it derives plausible-looking structured output from keywords in the
  transcript. To swap in a real provider, point `AI_LLM_CLIENT` at a class implementing
  `LLMClient.generate()` — `OpenAILLMClient` in the same file documents exactly where that plugs
  in. Set `AI_SIMULATE_FAILURE=true` if you want to force the graceful-failure path on demand.
- **SQLite by default, Postgres-ready.** Zero setup for review; set `DATABASE_URL` (e.g.
  `postgres://user:pass@localhost:5432/dbname`) to run against Postgres instead, no model changes
  needed since nothing here uses a Postgres-only field type.
- **Celery runs in eager (synchronous, in-process) mode by default**
  (`CELERY_TASK_ALWAYS_EAGER=True`), so there's no broker or worker needed to run or test the flow.
  Set `CELERY_TASK_ALWAYS_EAGER=false` and point `CELERY_BROKER_URL` at a real broker (e.g.
  `redis://localhost:6379/0`) for genuine async execution — no application code changes required.
- **Auth is Django's built-in `User` plus a minimal `UserProfile.role` field**
  (`agent`/`supervisor`), standing in for the product's existing (assumed already built)
  authentication/RBAC system, per the assignment's background section.
- **No frontend or mobile code.** Both stay architecture-only, a deliberate scope call — see
  [docs/02-architecture.md](docs/02-architecture.md) for the Web Agent Panel and Mobile App
  sections.
- **WebSocket delivery is design-only.** `conversations/events.py::publish_summary_event()` is a
  seam (it just logs today) rather than a real Django Channels consumer — see
  [docs/02-architecture.md](docs/02-architecture.md#websocketevent-handling) for the full design
  and exactly what a real implementation would change.

## Repository layout

```
config/                  Django project settings, URLs, Celery app
conversations/            The one app implementing the vertical slice
  models.py                Conversation, ConversationMessage, ConversationSummary,
                            SummaryAuditLog (append-only), FollowUpTask, UserProfile
  ai/
    schemas.py              Pydantic SummaryOutput contract + validation
    prompts.py               Versioned system prompt
    client.py                 LLMClient ABC, MockLLMClient (default), OpenAILLMClient (stub)
    service.py                 Orchestration: call → validate → persist → audit → event
  tasks.py                  Celery task wrapper (eager by default)
  events.py                 WebSocket seam (publish_summary_event)
  permissions.py            Object-level IsConversationParticipant
  serializers.py             DRF serializers
  views.py / urls.py         The 4 API endpoints
  tests/                    15 automated tests
docs/                     Written deliverables (see table above)
```
