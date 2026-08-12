import logging

from celery import shared_task

logger = logging.getLogger("conversations.tasks")


@shared_task(name="conversations.generate_summary")
def generate_summary_task(conversation_id: str) -> str:
    """Background entry point for AI summary generation.

    Runs synchronously today (CELERY_TASK_ALWAYS_EAGER=True by default, see
    config/settings.py) so the project needs no broker/worker to run or
    test. Flip that setting off and point CELERY_BROKER_URL at a real broker
    to run this asynchronously without touching this file.

    Deliberately imported lazily (function-local imports) so Celery worker
    boot doesn't need Django's app registry ready before this module loads.
    """
    from conversations.ai.service import generate_summary_for_conversation
    from conversations.models import Conversation

    conversation = Conversation.objects.get(id=conversation_id)
    summary = generate_summary_for_conversation(conversation)
    return summary.status
