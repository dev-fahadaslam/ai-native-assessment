import pytest
from rest_framework.test import APIClient

from conversations.models import ConversationSummary, FollowUpTask
from conversations.tests.factories import (
    ConversationFactory,
    ConversationMessageFactory,
    UserProfileFactory,
    agent_with_profile,
)


@pytest.fixture
def api_client():
    return APIClient()


def summary_url(conversation_id):
    return f"/api/conversations/{conversation_id}/summary/"


def approve_url(conversation_id):
    return f"/api/conversations/{conversation_id}/summary/approve/"


@pytest.mark.django_db
def test_generate_requires_authentication(api_client):
    conversation = ConversationFactory()
    response = api_client.post(summary_url(conversation.id))
    assert response.status_code == 401


@pytest.mark.django_db
def test_generate_rejects_agent_not_assigned_to_conversation(api_client):
    conversation = ConversationFactory()
    other_agent = agent_with_profile()
    api_client.force_authenticate(other_agent)

    response = api_client.post(summary_url(conversation.id))

    assert response.status_code == 403


@pytest.mark.django_db
def test_full_generate_edit_approve_flow_creates_follow_up_task(api_client):
    conversation = ConversationFactory()
    UserProfileFactory(user=conversation.agent)
    ConversationMessageFactory(conversation=conversation, text="I'd like to request a refund.")
    api_client.force_authenticate(conversation.agent)

    generate_response = api_client.post(summary_url(conversation.id))
    assert generate_response.status_code == 202
    # CELERY_TASK_ALWAYS_EAGER=True in test settings -> generation already ran synchronously.
    assert generate_response.data["status"] == ConversationSummary.STATUS_READY_FOR_REVIEW
    assert generate_response.data["ai_summary"]["followUpRequired"] is True

    get_response = api_client.get(summary_url(conversation.id))
    assert get_response.status_code == 200
    assert get_response.data["status"] == ConversationSummary.STATUS_READY_FOR_REVIEW

    edit_payload = {
        "summary": "Customer requested a refund for a duplicate charge.",
        "issue": "Duplicate charge on customer's card.",
        "resolution": "Refund initiated; awaiting processing.",
        "sentiment": "neutral",
        "followUpRequired": True,
        "followUpAction": "Confirm refund posted within 3 business days.",
    }
    patch_response = api_client.patch(summary_url(conversation.id), edit_payload, format="json")
    assert patch_response.status_code == 200
    assert patch_response.data["edited_summary"] == edit_payload

    approve_response = api_client.post(approve_url(conversation.id))
    assert approve_response.status_code == 200
    assert approve_response.data["status"] == ConversationSummary.STATUS_APPROVED
    assert approve_response.data["approved_by"] == conversation.agent.username
    assert approve_response.data["follow_up_task"]["description"] == edit_payload["followUpAction"]

    assert FollowUpTask.objects.filter(conversation=conversation, auto_created=True).count() == 1

    summary = conversation.summary
    audit_actions = list(summary.audit_log.values_list("action", flat=True))
    assert audit_actions == ["ai_generated", "agent_edited", "approved"]


@pytest.mark.django_db
def test_supervisor_can_approve_any_conversation(api_client):
    conversation = ConversationFactory()
    ConversationMessageFactory(conversation=conversation, text="Thanks, all good now.")
    supervisor = agent_with_profile(role="supervisor")
    agent_client = APIClient()
    agent_client.force_authenticate(conversation.agent)
    agent_client.post(summary_url(conversation.id))

    supervisor_client = APIClient()
    supervisor_client.force_authenticate(supervisor)
    response = supervisor_client.post(approve_url(conversation.id))

    assert response.status_code == 200
    assert response.data["approved_by"] == supervisor.username


@pytest.mark.django_db
def test_cannot_approve_twice(api_client):
    conversation = ConversationFactory()
    ConversationMessageFactory(conversation=conversation)
    api_client.force_authenticate(conversation.agent)
    api_client.post(summary_url(conversation.id))

    first = api_client.post(approve_url(conversation.id))
    second = api_client.post(approve_url(conversation.id))

    assert first.status_code == 200
    assert second.status_code == 409


@pytest.mark.django_db
def test_cannot_edit_after_approval(api_client):
    conversation = ConversationFactory()
    ConversationMessageFactory(conversation=conversation)
    api_client.force_authenticate(conversation.agent)
    api_client.post(summary_url(conversation.id))
    api_client.post(approve_url(conversation.id))

    edit_payload = {
        "summary": "x",
        "issue": "x",
        "resolution": "x",
        "sentiment": "neutral",
        "followUpRequired": False,
    }
    response = api_client.patch(summary_url(conversation.id), edit_payload, format="json")

    assert response.status_code == 409


@pytest.mark.django_db
def test_edit_rejects_follow_up_required_without_action(api_client):
    conversation = ConversationFactory()
    ConversationMessageFactory(conversation=conversation)
    api_client.force_authenticate(conversation.agent)
    api_client.post(summary_url(conversation.id))

    edit_payload = {
        "summary": "x",
        "issue": "x",
        "resolution": "x",
        "sentiment": "neutral",
        "followUpRequired": True,
        "followUpAction": None,
    }
    response = api_client.patch(summary_url(conversation.id), edit_payload, format="json")

    assert response.status_code == 400


@pytest.mark.django_db
@pytest.mark.parametrize("client_settings", [{"AI_SIMULATE_FAILURE": True}])
def test_generation_failure_does_not_block_getting_current_state(
    api_client, settings, client_settings
):
    for key, value in client_settings.items():
        setattr(settings, key, value)

    conversation = ConversationFactory()
    ConversationMessageFactory(conversation=conversation)
    api_client.force_authenticate(conversation.agent)

    response = api_client.post(summary_url(conversation.id))

    assert response.status_code == 202
    assert response.data["status"] == ConversationSummary.STATUS_FAILED
    assert response.data["generation_error"]
