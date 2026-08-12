# Use of AI — Disclosure

This section is kind of testing itself, so I'm describing what actually happened during this build
rather than writing up a hypothetical process.

## Which AI tools I used

Claude Code (Sonnet 5), and only that, for the whole assignment — planning, implementation, and
the documentation itself.

## What I delegated to AI

Once I'd set direction, more or less everything else: the Django project and app scaffolding, the
full data model, the AI service/client/schema layer, the DRF serializers/views/permissions, all 15
tests, linting and formatting, and the first draft of every document under `docs/`.

## What I decided or controlled myself

Before any code got written, I had Claude Code go into plan mode and put together a written plan
rather than just start implementing off a one-line ask. That's where I made the calls that actually
shape the deliverable:

- **Stack** — Python/Django end to end, instead of the Node/TS stack the assignment suggests (which
  it explicitly allows, if you can justify it).
- **UI scope** — no frontend code. The Web Agent Panel stays architecture-only. That kept the
  time-box realistic and put the actual engineering effort into the backend, which is what's graded
  under "Code Quality" and "AI/LLM Engineering" anyway.
- **WebSocket scope** — design-only, with a `publish_summary_event()` seam in code rather than a
  real Django Channels consumer. The full design is written up, but building out Channels/Redis
  infrastructure for a mocked LLM call didn't seem worth the time.

Everything downstream of those three decisions — the exact shape of the data model (why
`SummaryAuditLog` is append-only instead of a mutable history column), the retry/failure semantics
(one in-process retry rather than exponential backoff, with a note on where that would move in
production), the 403-vs-409 status code split, and the content of every doc — was Claude Code's
output, which I then reviewed against the assignment brief rather than writing line by line myself.
I treated my job here as being the engineer accountable for the outcome, not the author of every
line. Which is, I think, actually the point of this assignment.

## One example where the AI produced a bad or incomplete solution

While building the API layer, Claude Code wrote a test asserting that an unauthenticated request to
`POST /conversations/{id}/summary/` should return `401`. It failed. The endpoint was actually
returning `403`.

The cause wasn't obvious from reading `views.py` or `permissions.py` — both looked fine. It turned
out to be a DRF quirk: `DEFAULT_AUTHENTICATION_CLASSES` had been scaffolded as
`[SessionAuthentication, BasicAuthentication]`, and DRF's `APIView.handle_exception` quietly
downgrades a `NotAuthenticated` (401) to a `403` whenever the *first* configured authenticator
can't issue a `WWW-Authenticate` challenge header — which `SessionAuthentication` can't. The fix
was reordering to `[BasicAuthentication, SessionAuthentication]`, which also happens to be the more
correct behavior for an API: an unauthenticated caller should get a real 401 challenge, not a 403.

How this got caught: a specific test case that was part of the Definition of Done
(`test_generate_requires_authentication` in `conversations/tests/test_api.py`). This is basically
the whole argument for [03-ai-orchestration.md](03-ai-orchestration.md)'s prompts requiring named
test cases instead of a vague "add tests," and for running the full suite myself instead of taking
the implementation on faith because the code looked reasonable. How it got fixed: rather than take
the easy way out and just change the test to expect 403, I had Claude Code read the actual DRF
source (`inspect.getsource` on `APIView.handle_exception`) to confirm what was really going on
before touching anything, then fix the actual cause — authenticator order — instead of papering
over the symptom. A smaller version of the same pattern showed up with the Celery broker default
too (`redis://` pointing at a package that wasn't even installed, which broke task calls even in
eager mode) — same approach both times: read the real traceback, find the real cause, fix
configuration instead of suppressing the error.

The thing worth naming here is that the AI's first pass looked plausible and was wrong in a way
that only a test caught — not a read of the code. That's basically the whole case for treating
automated tests as a hard requirement in the Definition of Done rather than something you add
later if there's time, and for not trusting "the code compiles and reads fine" as proof that an
AI-generated change actually works.
