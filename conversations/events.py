import logging

logger = logging.getLogger("conversations.events")


def publish_summary_event(*, conversation_id: str, event_type: str, payload: dict) -> None:
    """Notify the web agent panel (and anything else subscribed) that a summary changed state.

    This is a deliberately thin seam. In production this would push to a
    Django Channels group scoped to the conversation/agent, e.g.:

        from channels.layers import get_channel_layer
        from asgiref.sync import async_to_sync
        async_to_sync(get_channel_layer().group_send)(
            f"conversation.{conversation_id}",
            {"type": "summary.event", "event_type": event_type, "payload": payload},
        )

    See docs/02-architecture.md for the full WebSocket design (groups,
    auth-on-connect, message schema, fallback to polling GET
    /api/conversations/{id}/summary). Kept as a log line here so swapping in
    a real Channels consumer later is a one-function change with no callers
    to touch.
    """
    logger.info(
        "summary_event conversation_id=%s event_type=%s payload=%s",
        conversation_id,
        event_type,
        payload,
    )
