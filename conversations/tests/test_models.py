import pytest

from conversations.models import ConversationSummary
from conversations.tests.factories import ConversationFactory


@pytest.mark.django_db
def test_final_summary_prefers_edited_over_ai_summary():
    conversation = ConversationFactory()
    summary = ConversationSummary.objects.create(
        conversation=conversation,
        ai_summary={"summary": "ai version"},
        edited_summary=None,
    )
    assert summary.final_summary == {"summary": "ai version"}

    summary.edited_summary = {"summary": "agent-corrected version"}
    summary.save()
    assert summary.final_summary == {"summary": "agent-corrected version"}


@pytest.mark.django_db
def test_final_summary_none_when_nothing_generated_yet():
    conversation = ConversationFactory()
    summary = ConversationSummary.objects.create(conversation=conversation)
    assert summary.final_summary is None
