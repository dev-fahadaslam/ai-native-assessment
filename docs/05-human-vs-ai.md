# Human vs AI Responsibility

## The line I draw, in one sentence

AI acts on its own for anything that's scoped, reversible, and gets reviewed before it takes
effect. A human decides anything that's ambiguous, hard to undo, or reaches beyond the codebase
itself — data, customers, infrastructure, other people's access. That "reviewed before it takes
effect" part matters: even the coding row below, which I've called AI-autonomous, still goes
through a PR gate before merging. Nothing here means "AI does it and nobody looks."

| Activity | Who | Why |
|---|---|---|
| **Architecture** | Human decides; AI can draft options | Decisions like data model shape, sync vs. async, where a service boundary sits, all encode tradeoffs an AI can't fully weigh — cost, what the team already knows, "we got burned by this exact thing last time." AI is genuinely useful for sketching two or three options with tradeoffs attached (I used that pattern a lot on this assignment), but a person picks. |
| **Jira task creation** | AI drafts, human signs off before it's handed out | A bad decomposition — tasks too big, missing acceptance criteria, a hidden dependency nobody noticed — doesn't just cost one engineer some time. With five agents running at once it turns into five wasted branches. It's cheap for a human to catch this before tickets go out, and expensive to discover it after agents have already started building on the wrong assumption. |
| **Coding, inside a scoped ticket** | AI-autonomous, gated by PR review | This is really the whole point of AI-orchestrated development — an agent handed a frozen contract, a file allowlist, and a Definition of Done (see [03-ai-orchestration.md](03-ai-orchestration.md)) can implement and test it without anyone watching every keystroke. The PR is the gate, not constant supervision. |
| **Database migrations** | AI generates the files; a human reviews before they touch real data | A migration file is safe to generate, and cheap to review as a diff. Running that migration against a production database with real rows in it is a different story — you can't just "edit the file again" to undo it. I wouldn't let an agent apply a migration anywhere outside a local or test database without a human deliberately running it against staging or prod first. |
| **Testing** | AI writes tests on its own; a human spot-checks they test the right thing | An agent should always write tests for its own code (it's in the Definition of Done in [03-ai-orchestration.md](03-ai-orchestration.md)). The risk isn't the absence of tests — it's tests that just assert the code does whatever it does, rather than what the requirement actually asked for. Someone needs to at least skim whether the acceptance criteria got tested, not just the implementation. |
| **Pull-request review** | AI does a first pass; a human gives final approval | An AI review pass is good at exactly the stuff in the Definition of Done checklists in [03-ai-orchestration.md](03-ai-orchestration.md) — scope creep, missing tests, style drift. It's not good at "is this actually what we want the product to do," which needs context a human reviewer has and an AI one usually doesn't. Merge authority stays with a person. |
| **Refactoring** | AI-assisted, inside boundaries a human sets | Small mechanical refactors — renames, extracting a function, updating call sites — inside a ticket's existing scope are fine for an agent to just do. A refactor that crosses modules or touches a shared interface is basically an architecture decision wearing a different hat, so a human should scope what's being refactored and why before an agent starts touching a lot of files, otherwise you get the "large low-quality PR touching unrelated code" problem from [06-multi-agent-coordination.md](06-multi-agent-coordination.md). |
| **Production deployment** | Human-gated, even if the pipeline is automated | Deployment is the point where a change stops being hypothetical and starts affecting real customers. Even with full CI/CD, someone should be deliberately deciding "yes, ship this now" — especially here, where the feature touches customer data and creates tasks automatically. |
| **Infrastructure** | Human-only | New services, scaling changes, network or security group changes — these have blast radius well beyond the feature being built, and often can't be fully tested before they affect something shared. This sits in the same bucket as other destructive operations: reversible in theory, expensive in practice. |
| **Security-sensitive changes** | Human-only, with a real security review | Auth logic, permission checks, anything touching PII or credentials — an agent can and should write the first draft (the `IsConversationParticipant` permission class in this repo was agent-written, from the CS-106 prompt), but a human has to review it specifically looking for "this looks correct but isn't" — like the `approved_by` forgery risk I explicitly called out in that same prompt. An AI reviewer catches known patterns well. It doesn't reliably catch a novel privilege-escalation path that only shows up when a human actually threat-models it. |
| **Incident response** | Human-led; AI helps diagnose, doesn't decide | During an incident, an AI agent is a genuinely useful research assistant — grepping logs, summarizing a stack trace, suggesting likely root causes — but a human should own the actual calls: roll back or forward, what to tell customers, when it's actually resolved. This is the one moment where being "mostly right, occasionally confidently wrong" costs the most, and there's no PR gate to catch a bad autonomous action taken live against production. |

## The pattern underneath the table

Every human-only row above has one of two things going on: it's expensive or impossible to undo
(a migration against real data, a prod deploy, an infra change), or it needs judgment about
something that lives outside the code entirely — product intent, how much risk the org is willing
to carry, a security threat model. Every AI-autonomous row, on the other hand, is scoped, gets
reviewed before it does anything, and is cheap to redo if it's wrong. That's not a rule I invented
specifically for this assignment, either — it's basically the same shape as "when does a
capable-but-fallible agent need a human in the loop" in general.
