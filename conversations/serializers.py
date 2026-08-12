from rest_framework import serializers

from .ai.schemas import SummaryOutput
from .models import ConversationSummary, FollowUpTask, SummaryAuditLog


class SummaryContentSerializer(serializers.Serializer):
    """Shape an agent's edit must conform to -- mirrors ai.schemas.SummaryOutput so an
    edited summary is held to the same contract as the AI-generated one."""

    summary = serializers.CharField(max_length=4000)
    issue = serializers.CharField(max_length=1000)
    resolution = serializers.CharField(max_length=1000)
    sentiment = serializers.ChoiceField(choices=["positive", "neutral", "negative"])
    followUpRequired = serializers.BooleanField()
    followUpAction = serializers.CharField(max_length=1000, allow_null=True, required=False)

    def validate(self, attrs):
        try:
            SummaryOutput(**attrs)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc
        return attrs


class SummaryAuditLogSerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()

    class Meta:
        model = SummaryAuditLog
        fields = ["action", "actor", "snapshot", "created_at"]

    def get_actor(self, obj):
        return obj.actor.username if obj.actor else None


class ConversationSummarySerializer(serializers.ModelSerializer):
    approved_by = serializers.SerializerMethodField()
    final_summary = serializers.JSONField(read_only=True)
    audit_log = SummaryAuditLogSerializer(many=True, read_only=True)

    class Meta:
        model = ConversationSummary
        fields = [
            "status",
            "ai_summary",
            "edited_summary",
            "final_summary",
            "ai_model_version",
            "prompt_version",
            "generation_error",
            "approved_by",
            "approved_at",
            "created_at",
            "updated_at",
            "audit_log",
        ]

    def get_approved_by(self, obj):
        return obj.approved_by.username if obj.approved_by else None


class FollowUpTaskSerializer(serializers.ModelSerializer):
    class Meta:
        model = FollowUpTask
        fields = ["id", "description", "status", "auto_created", "created_at"]
