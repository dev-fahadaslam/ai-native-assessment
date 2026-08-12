import uuid

from django.conf import settings
from django.db import models


class UserProfile(models.Model):
    """Minimal role marker.

    The real product already has authentication/RBAC (per the assignment
    background) -- this stands in for it so permission checks in this slice
    have something real to check against.
    """

    ROLE_AGENT = "agent"
    ROLE_SUPERVISOR = "supervisor"
    ROLE_CHOICES = [
        (ROLE_AGENT, "Agent"),
        (ROLE_SUPERVISOR, "Supervisor"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_AGENT)

    def __str__(self):
        return f"{self.user.username} ({self.role})"


class Conversation(models.Model):
    STATUS_OPEN = "open"
    STATUS_CLOSED = "closed"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Open"),
        (STATUS_CLOSED, "Closed"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer_id = models.CharField(max_length=64)
    agent = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="conversations"
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Conversation {self.id} ({self.customer_id})"


class ConversationMessage(models.Model):
    SENDER_CUSTOMER = "customer"
    SENDER_AGENT = "agent"
    SENDER_CHOICES = [
        (SENDER_CUSTOMER, "Customer"),
        (SENDER_AGENT, "Agent"),
    ]

    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="messages"
    )
    sender = models.CharField(max_length=20, choices=SENDER_CHOICES)
    text = models.TextField()
    sent_at = models.DateTimeField()

    class Meta:
        ordering = ["sent_at"]

    def __str__(self):
        return f"{self.sender}: {self.text[:40]}"


class ConversationSummary(models.Model):
    """The mutable "current state" of a conversation's summary.

    Full history of how it got here lives in SummaryAuditLog -- this table
    only needs to answer "what is true right now".
    """

    STATUS_PENDING = "pending"
    STATUS_GENERATING = "generating"
    STATUS_READY_FOR_REVIEW = "ready_for_review"
    STATUS_FAILED = "failed"
    STATUS_APPROVED = "approved"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_GENERATING, "Generating"),
        (STATUS_READY_FOR_REVIEW, "Ready for review"),
        (STATUS_FAILED, "Failed"),
        (STATUS_APPROVED, "Approved"),
    ]

    conversation = models.OneToOneField(
        Conversation, on_delete=models.CASCADE, related_name="summary"
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)

    ai_summary = models.JSONField(null=True, blank=True)
    edited_summary = models.JSONField(null=True, blank=True)

    ai_model_version = models.CharField(max_length=64, blank=True, default="")
    prompt_version = models.CharField(max_length=16, blank=True, default="")
    generation_error = models.TextField(blank=True, default="")

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_summaries",
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Summary for {self.conversation_id} [{self.status}]"

    @property
    def final_summary(self):
        """The version visible in customer conversation history once approved."""
        return self.edited_summary or self.ai_summary


class SummaryAuditLog(models.Model):
    """Append-only trail: AI-generated version, agent edits, approval -- who, when, what."""

    ACTION_AI_GENERATED = "ai_generated"
    ACTION_GENERATION_FAILED = "generation_failed"
    ACTION_AGENT_EDITED = "agent_edited"
    ACTION_APPROVED = "approved"
    ACTION_CHOICES = [
        (ACTION_AI_GENERATED, "AI generated"),
        (ACTION_GENERATION_FAILED, "Generation failed"),
        (ACTION_AGENT_EDITED, "Agent edited"),
        (ACTION_APPROVED, "Approved"),
    ]

    summary = models.ForeignKey(
        ConversationSummary, on_delete=models.CASCADE, related_name="audit_log"
    )
    action = models.CharField(max_length=32, choices=ACTION_CHOICES)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    snapshot = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.action} on summary {self.summary_id} at {self.created_at}"


class FollowUpTask(models.Model):
    STATUS_OPEN = "open"
    STATUS_DONE = "done"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Open"),
        (STATUS_DONE, "Done"),
    ]

    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="follow_up_tasks"
    )
    summary = models.ForeignKey(
        ConversationSummary, on_delete=models.CASCADE, related_name="follow_up_tasks"
    )
    description = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN)
    auto_created = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"FollowUp({self.conversation_id}): {self.description[:40]}"
