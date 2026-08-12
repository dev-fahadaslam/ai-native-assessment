import json
from abc import ABC, abstractmethod

from django.conf import settings


class LLMTransientError(Exception):
    """Raised for retryable failures: timeouts, rate limits, 5xx from the provider."""


class LLMClient(ABC):
    @abstractmethod
    def generate(self, system_prompt: str, user_prompt: str) -> str:
        """Return the raw text response from the model. Raise LLMTransientError on
        retryable failures; let anything else propagate as a non-retryable failure."""


class MockLLMClient(LLMClient):
    """Deterministic stand-in for a real provider call.

    The assignment explicitly allows mocking the LLM call -- this is the
    default client (see settings.AI_LLM_CLIENT) so the whole flow runs with
    no API key. Behavior is derived from transcript keywords so the demo
    still produces varied, plausible-looking output, and reads
    AI_SIMULATE_FAILURE at call time (not init time) so tests can toggle it
    with override_settings.
    """

    NEGATIVE_WORDS = ("angry", "frustrated", "unacceptable", "furious", "terrible")
    POSITIVE_WORDS = ("thank", "great", "appreciate", "excellent")
    FOLLOWUP_WORDS = ("refund", "cancel", "escalate", "callback", "call back", "manager")

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        if getattr(settings, "AI_SIMULATE_FAILURE", False):
            raise LLMTransientError("Simulated transient LLM failure (AI_SIMULATE_FAILURE=true)")

        transcript = user_prompt.lower()

        if any(w in transcript for w in self.NEGATIVE_WORDS):
            sentiment = "negative"
        elif any(w in transcript for w in self.POSITIVE_WORDS):
            sentiment = "positive"
        else:
            sentiment = "neutral"

        follow_up_required = any(w in transcript for w in self.FOLLOWUP_WORDS)

        return json.dumps(
            {
                "summary": "Customer contacted support and the agent addressed the reported issue "
                "during the conversation.",
                "issue": "Customer reported a problem with their account or order.",
                "resolution": "Agent investigated and took corrective action during the call.",
                "sentiment": sentiment,
                "followUpRequired": follow_up_required,
                "followUpAction": (
                    "Follow up with customer to confirm resolution and close the loop."
                    if follow_up_required
                    else None
                ),
            }
        )


class OpenAILLMClient(LLMClient):
    """Real integration point -- intentionally not wired up in this slice.

    Per the assignment ("you may mock the actual LLM call... we care
    significantly more about architecture than connecting to a real paid AI
    API"), this class documents exactly where and how a real provider call
    would plug in without shipping an untested integration against a paid API.
    """

    def __init__(self, model: str = "gpt-4o", timeout_seconds: float = 15.0):
        self.model = model
        self.timeout_seconds = timeout_seconds

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        raise NotImplementedError(
            "OpenAILLMClient is a documented integration point, not wired to a live API in "
            "this slice. A real implementation would call the provider's chat/completions "
            "endpoint with response_format={'type': 'json_object'} (or function-calling/"
            "structured-output mode), request timeout=self.timeout_seconds, and translate "
            "provider timeout/rate-limit/5xx errors into LLMTransientError so the retry policy "
            "in conversations.ai.service applies uniformly regardless of provider."
        )
