# Coordinating 5 Simultaneous AI Coding Agents

## The core idea

Every failure mode the assignment lists — agents colliding on the same file, conflicting
architecture, broken interfaces, tests that pass alone but fail once everything's merged — traces
back to the same root cause: an agent made a decision that another agent's work depended on,
without that decision being pinned down and visible before either of them started. The fix isn't a
smarter agent. It's removing the chance for that collision to happen in the first place, at the
point tickets get handed out, not afterward.

## 1. Freeze contracts before any agent starts

Before CS-102 through CS-109 go out to five agents, I write down, in the tickets themselves:

- every model field and its type, as `conversations/models.py` looks at decomposition time
- every endpoint's request/response shape (the `conversations/serializers.py` shapes, the status
  codes)
- every cross-module function signature an agent will call but not implement itself — CS-104's
  agent needs to know `generate_summary_task.delay(conversation_id: str)` exists and what it does
  even before CS-103 actually merges, so it codes against that signature as agreed at decomposition
  time, not against whatever CS-103 eventually ships

This is really just [01-jira-breakdown.md](01-jira-breakdown.md)'s dependency graph and
[03-ai-orchestration.md](03-ai-orchestration.md)'s scoped prompts, applied on purpose. Deciding the
technical shape before work starts isn't something special to multi-agent work — it matters more
once agents run in parallel, because there's no moment where someone notices a contract was fuzzy
and fixes it before a second agent guesses wrong too.

## 2. One agent, one non-overlapping file set, always

Every ticket in [01-jira-breakdown.md](01-jira-breakdown.md) comes with an explicit file allowlist
(both example prompts in [03-ai-orchestration.md](03-ai-orchestration.md) show this). Running five
agents against this epic would look something like:

| Agent | Ticket | Files it may touch |
|---|---|---|
| 1 | CS-102 (AI service) | `conversations/ai/**`, `conversations/tests/test_ai_service.py` |
| 2 | CS-104/105 (generate/get/edit endpoints) | `conversations/views.py` (new classes only), `conversations/serializers.py`, `conversations/urls.py`, `conversations/tests/test_api.py` |
| 3 | CS-106 (approve endpoint) | same files as Agent 2, but only after Agent 2's PR merges — see §3 |
| 4 | CS-109 (mobile summary view) | mobile repo only, zero overlap with the Django repo by construction |
| 5 | CS-110 (observability) | log statements inside files Agents 1–3 own — see §3 for how this avoids stepping on them |

This on its own rules out "two agents modifying the same code" and "agents changing unrelated
code" — an agent literally has nowhere to put a change outside its list, so any attempt to is an
obvious, rejectable diff in review. It also heads off "duplicated implementation": if two tickets
seem to need the same utility function, that's a decomposition mistake caught at planning time
(§1), not something two agents each independently discover and solve twice.

## 3. Sequence anything that has to touch the same file — don't force it to be parallel

Agents 2 and 3 above both need to add classes to `views.py`. Running them at the same time against
the same file basically guarantees a merge conflict at best, or one of them silently overwriting
the other's change at worst. So instead, Agent 3's ticket is blocked in Jira, with an explicit
dependency link, until Agent 2's PR lands on the integration branch, and Agent 3 starts from that
post-merge state. That's slower than "five agents, always fully parallel" — on purpose. Real
parallelism only happens between agents whose files never intersect (1, 2, and 4 above); anything
that does intersect gets staged instead. Agent 5's observability work follows the same pattern — it
adds log lines to files agents 1 through 3 already own, so it runs last, touching each file exactly
once after its owner is done with it.

## 4. Short-lived branches plus an integration branch, not five branches racing to `main`

Each agent works off a shared `integration/ai-summary-feature` branch, not off `main` directly.
PRs merge into that integration branch, where the full test suite runs on every merge, not just the
new tests. This is what actually catches "tests pass individually but fail once integrated" —
Agent 1's mocked `LLMClient` interface and Agent 2's endpoint code can both be well-tested on their
own, but the only way to prove they actually fit together is to run Agent 2's API tests against
Agent 1's real merged service, not a stub Agent 2's own agent wrote (which would just encode Agent
2's assumptions about the contract right back at itself). Only once the integration branch is green
as a whole does it merge to `main`, as one PR, reviewed as a complete slice of the feature.

## 5. A designated integrator owns conflicts that slip through

File ownership doesn't prevent everything. Say CS-102's agent realizes halfway through that
`ai_summary` needs an extra field that isn't in the frozen contract. It doesn't get to just change
`models.py` on its own — that's outside its scope allowlist (§2) — so it stops and raises the
conflict with an integrator: a specific human role, or possibly a review-focused agent invocation
with authority to flag things but not to merge anything. That person's job is exactly this —
resolve whatever cross-cutting question came up mid-flight, update the frozen contract if it needs
updating, and let any other in-flight agent know if something they're relying on just changed.
This is also who catches "conflicting architectural approaches" in practice — say Agent 2 quietly
decides `GET /summary/` should return `200` with an empty body instead of `404` for "no summary
yet," which doesn't match what Agent 4 (mobile) was told to expect.

## 6. Keep PRs small and single-purpose — make the ticket enforce it, don't just hope

"Large low-quality pull requests" is usually a symptom of tickets that were too big to begin with.
[01-jira-breakdown.md](01-jira-breakdown.md)'s sizing note covers this: every AI-agent-safe ticket
is scoped to one or two files and one acceptance criterion you could actually fail a test against.
A PR that's grown past its ticket's file allowlist is out of scope by definition, and that's
something an AI review pass can flag mechanically before a human has to sit down and read a
900-line diff (see the AI-review step in [03-ai-orchestration.md](03-ai-orchestration.md)'s
pipeline).

## Failure mode → mitigation, at a glance

| Failure mode | Mitigation |
|---|---|
| Two agents modifying the same code | Per-agent file allowlists (§2); sequencing when overlap is unavoidable (§3) |
| Conflicting architectural approaches | Contracts frozen before agents start (§1); integrator resolves anything that comes up mid-flight (§5) |
| Duplicated implementation | Caught at decomposition, not discovered independently by two agents (§1) |
| Broken interfaces between services | Agents code against a frozen signature, not each other's in-progress code (§1); integration branch runs the real merged code together, not stubs (§4) |
| Large low-quality PRs | Tickets scoped to one file set + one acceptance criterion; AI review flags scope overrun mechanically (§6) |
| Agents changing unrelated code | File allowlists make any such change an obviously rejectable diff (§2) |
| Tests pass individually, fail integrated | Integration branch runs the full suite against real merged code from all agents, not per-agent stubs (§4) |
