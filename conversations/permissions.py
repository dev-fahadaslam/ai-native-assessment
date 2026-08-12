from rest_framework import permissions

from .models import UserProfile


class IsConversationParticipant(permissions.BasePermission):
    """Object-level check: only the conversation's assigned agent or a supervisor
    may view/edit/approve its summary. Prevents one agent from reading or
    approving another agent's customer conversations."""

    def has_object_permission(self, request, view, obj):
        conversation = obj
        if conversation.agent_id == request.user.id:
            return True
        profile = getattr(request.user, "profile", None)
        return bool(profile and profile.role == UserProfile.ROLE_SUPERVISOR)
