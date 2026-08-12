import logging

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .events import publish_summary_event
from .models import Conversation, ConversationSummary, FollowUpTask, SummaryAuditLog
from .permissions import IsConversationParticipant
from .serializers import (
    ConversationSummarySerializer,
    FollowUpTaskSerializer,
    SummaryContentSerializer,
)
from .tasks import generate_summary_task

logger = logging.getLogger("conversations.views")


class ConversationScopedView(APIView):
    permission_classes = [IsAuthenticated, IsConversationParticipant]

    def get_conversation(self, conversation_id):
        conversation = get_object_or_404(Conversation, id=conversation_id)
        self.check_object_permissions(self.request, conversation)
        return conversation


class SummaryView(ConversationScopedView):
    """POST /conversations/{id}/summary/    -- trigger AI generation
    GET  /conversations/{id}/summary/    -- fetch current summary/status
    PATCH /conversations/{id}/summary/   -- agent edits the summary content
    """

    def post(self, request, conversation_id):
        conversation = self.get_conversation(conversation_id)
        summary, _ = ConversationSummary.objects.get_or_create(conversation=conversation)
        summary.status = ConversationSummary.STATUS_PENDING
        summary.save(update_fields=["status", "updated_at"])

        # Requirement #9: generation failures must not block the agent. Enqueuing
        # (rather than generating inline) means this request always returns fast
        # regardless of AI latency/failure, and generate_summary_for_conversation
        # itself never raises for LLM-related failures -- see conversations/ai/service.py.
        generate_summary_task.delay(str(conversation.id))

        summary.refresh_from_db()
        serializer = ConversationSummarySerializer(summary)
        return Response(serializer.data, status=status.HTTP_202_ACCEPTED)

    def get(self, request, conversation_id):
        conversation = self.get_conversation(conversation_id)
        summary = getattr(conversation, "summary", None)
        if summary is None:
            return Response({"detail": "No summary yet."}, status=status.HTTP_404_NOT_FOUND)
        return Response(ConversationSummarySerializer(summary).data)

    def patch(self, request, conversation_id):
        conversation = self.get_conversation(conversation_id)
        summary = get_object_or_404(ConversationSummary, conversation=conversation)

        if summary.status == ConversationSummary.STATUS_APPROVED:
            return Response(
                {"detail": "Cannot edit an already-approved summary."},
                status=status.HTTP_409_CONFLICT,
            )

        serializer = SummaryContentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        summary.edited_summary = serializer.validated_data
        summary.save(update_fields=["edited_summary", "updated_at"])

        SummaryAuditLog.objects.create(
            summary=summary,
            action=SummaryAuditLog.ACTION_AGENT_EDITED,
            actor=request.user,
            snapshot=summary.edited_summary,
        )
        return Response(ConversationSummarySerializer(summary).data)


class ApproveSummaryView(ConversationScopedView):
    """POST /conversations/{id}/summary/approve/"""

    def post(self, request, conversation_id):
        conversation = self.get_conversation(conversation_id)
        summary = get_object_or_404(ConversationSummary, conversation=conversation)

        if summary.status == ConversationSummary.STATUS_APPROVED:
            return Response(
                {"detail": "Summary already approved."}, status=status.HTTP_409_CONFLICT
            )
        if summary.status != ConversationSummary.STATUS_READY_FOR_REVIEW:
            return Response(
                {"detail": f"Cannot approve a summary in status '{summary.status}'."},
                status=status.HTTP_409_CONFLICT,
            )

        summary.status = ConversationSummary.STATUS_APPROVED
        summary.approved_by = request.user
        summary.approved_at = timezone.now()
        summary.save()

        final = summary.final_summary or {}
        SummaryAuditLog.objects.create(
            summary=summary,
            action=SummaryAuditLog.ACTION_APPROVED,
            actor=request.user,
            snapshot=final,
        )

        follow_up_task = None
        if final.get("followUpRequired"):
            follow_up_task = FollowUpTask.objects.create(
                conversation=conversation,
                summary=summary,
                description=final.get("followUpAction") or "Follow up with customer.",
            )
            logger.info(
                "follow_up_task_created conversation_id=%s task_id=%s",
                conversation.id,
                follow_up_task.id,
            )

        publish_summary_event(
            conversation_id=str(conversation.id),
            event_type="summary.approved",
            payload={"status": summary.status, "approved_by": request.user.username},
        )

        data = ConversationSummarySerializer(summary).data
        data["follow_up_task"] = (
            FollowUpTaskSerializer(follow_up_task).data if follow_up_task else None
        )
        return Response(data)
