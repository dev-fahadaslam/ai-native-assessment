import logging
import time

from django.conf import settings
from django.utils.module_loading import import_string

from conversations.events import publish_summary_event
from conversations.models import ConversationSummary, SummaryAuditLog

from .client import LLMClient, LLMTransientError
from .prompts import PROMPT_VERSION, SYSTEM_PROMPT, build_user_prompt
from .schemas import SummaryOutputValidationError, parse_summary_output

logger = logging.getLogger("conversations.ai")

# Bounded retry for THIS call: 1 retry on a transient provider error or on
# invalid/malformed structured output, then give up gracefully. This keeps
# the demo synchronous and simple; in production, transient provider errors
# would instead be retried at the Celery task level (task.retry with
# exponential backoff + jitter) so a stuck worker doesn't hold a thread in a
# tight loop -- see docs/02-architecture.md for the full retry strategy.
MAX_LLM_ATTEMPTS = 2


def _get_llm_client() -> LLMClient:
    client_cls = import_string(settings.AI_LLM_CLIENT)
    return client_cls()


def _build_transcript(conversation) -> str:
    return "\n".join(f"{m.sender}: {m.text}" for m in conversation.messages.all())


def generate_summary_for_conversation(conversation) -> ConversationSummary:
    """Generate (or regenerate) the AI summary for a conversation.

    Never raises for LLM-related failures (transient provider errors or
    invalid structured output) -- those are business-expected failure modes
    that must not block the agent from completing the conversation (req #9).
    The failure is persisted on the ConversationSummary as status='failed'
    plus a human-readable generation_error, and audited via SummaryAuditLog.

    Unexpected errors (e.g. a database failure) are allowed to propagate so
    they surface through Celery's failure handling / error monitoring
    instead of being silently swallowed here.
    """
    summary, _ = ConversationSummary.objects.get_or_create(conversation=conversation)
    summary.status = ConversationSummary.STATUS_GENERATING
    summary.save(update_fields=["status", "updated_at"])

    client = _get_llm_client()
    user_prompt = build_user_prompt(_build_transcript(conversation))

    last_error = None
    for attempt in range(1, MAX_LLM_ATTEMPTS + 1):
        started = time.monotonic()
        try:
            raw_output = client.generate(SYSTEM_PROMPT, user_prompt)
            parsed = parse_summary_output(raw_output)
        except LLMTransientError as exc:
            last_error = f"LLM provider error: {exc}"
            logger.warning(
                "ai_summary_transient_error conversation_id=%s attempt=%s",
                conversation.id,
                attempt,
            )
            continue
        except SummaryOutputValidationError as exc:
            last_error = f"Invalid AI output: {exc}"
            logger.warning(
                "ai_summary_invalid_output conversation_id=%s attempt=%s raw_output=%.200r",
                conversation.id,
                attempt,
                exc.raw_output,
            )
            continue
        else:
            latency_ms = int((time.monotonic() - started) * 1000)
            logger.info(
                "ai_summary_generated conversation_id=%s attempt=%s latency_ms=%s sentiment=%s",
                conversation.id,
                attempt,
                latency_ms,
                parsed.sentiment.value,
            )
            summary.ai_summary = parsed.model_dump(mode="json")
            summary.ai_model_version = getattr(client, "model", client.__class__.__name__)
            summary.prompt_version = PROMPT_VERSION
            summary.generation_error = ""
            summary.status = ConversationSummary.STATUS_READY_FOR_REVIEW
            summary.save()
            SummaryAuditLog.objects.create(
                summary=summary,
                action=SummaryAuditLog.ACTION_AI_GENERATED,
                snapshot=summary.ai_summary,
            )
            publish_summary_event(
                conversation_id=str(conversation.id),
                event_type="summary.ready_for_review",
                payload={"status": summary.status},
            )
            return summary

    logger.error(
        "ai_summary_generation_failed conversation_id=%s error=%s", conversation.id, last_error
    )
    summary.status = ConversationSummary.STATUS_FAILED
    summary.generation_error = last_error or "Unknown AI generation failure"
    summary.save()
    SummaryAuditLog.objects.create(
        summary=summary,
        action=SummaryAuditLog.ACTION_GENERATION_FAILED,
        snapshot={"error": summary.generation_error},
    )
    publish_summary_event(
        conversation_id=str(conversation.id),
        event_type="summary.generation_failed",
        payload={"status": summary.status, "error": summary.generation_error},
    )
    return summary
