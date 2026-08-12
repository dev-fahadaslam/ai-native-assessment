import pytest
from django.test import override_settings

from conversations.ai.client import LLMClient
from conversations.ai.service import generate_summary_for_conversation
from conversations.models import ConversationSummary, SummaryAuditLog
from conversations.tests.factories import ConversationFactory, ConversationMessageFactory


class BrokenLLMClient(LLMClient):
    """Test double: always returns output that fails schema validation."""

    def generate(self, system_prompt, user_prompt):
        return '{"summary": "not enough fields"}'


class AlwaysFailingLLMClient(LLMClient):
    """Test double: always raises a transient provider error."""

    def generate(self, system_prompt, user_prompt):
        from conversations.ai.client import LLMTransientError

        raise LLMTransientError("simulated provider outage")


@pytest.mark.django_db
def test_generate_summary_success_persists_ready_for_review():
    conversation = ConversationFactory()
    ConversationMessageFactory(conversation=conversation, text="Thanks for fixing my account!")

    summary = generate_summary_for_conversation(conversation)

    assert summary.status == ConversationSummary.STATUS_READY_FOR_REVIEW
    assert summary.ai_summary["sentiment"] == "positive"
    assert summary.generation_error == ""
    assert summary.prompt_version == "v1"
    assert summary.audit_log.filter(action=SummaryAuditLog.ACTION_AI_GENERATED).exists()


@pytest.mark.django_db
def test_generate_summary_detects_follow_up_keywords():
    conversation = ConversationFactory()
    ConversationMessageFactory(conversation=conversation, text="I want to request a refund.")

    summary = generate_summary_for_conversation(conversation)

    assert summary.ai_summary["followUpRequired"] is True
    assert summary.ai_summary["followUpAction"]


@pytest.mark.django_db
@override_settings(AI_LLM_CLIENT="conversations.tests.test_ai_service.BrokenLLMClient")
def test_invalid_ai_output_fails_gracefully_without_raising():
    conversation = ConversationFactory()
    ConversationMessageFactory(conversation=conversation)

    # Must not raise -- requirement #9: AI failures must not block the agent.
    summary = generate_summary_for_conversation(conversation)

    assert summary.status == ConversationSummary.STATUS_FAILED
    assert "Invalid AI output" in summary.generation_error
    assert summary.audit_log.filter(action=SummaryAuditLog.ACTION_GENERATION_FAILED).exists()


@pytest.mark.django_db
@override_settings(AI_LLM_CLIENT="conversations.tests.test_ai_service.AlwaysFailingLLMClient")
def test_transient_provider_error_fails_gracefully_after_retry():
    conversation = ConversationFactory()
    ConversationMessageFactory(conversation=conversation)

    summary = generate_summary_for_conversation(conversation)

    assert summary.status == ConversationSummary.STATUS_FAILED
    assert "LLM provider error" in summary.generation_error


@pytest.mark.django_db
@override_settings(AI_SIMULATE_FAILURE=True)
def test_ai_simulate_failure_setting_forces_failure_path():
    conversation = ConversationFactory()
    ConversationMessageFactory(conversation=conversation)

    summary = generate_summary_for_conversation(conversation)

    assert summary.status == ConversationSummary.STATUS_FAILED
