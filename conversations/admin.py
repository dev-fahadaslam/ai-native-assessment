from django.contrib import admin

from .models import (
    Conversation,
    ConversationMessage,
    ConversationSummary,
    FollowUpTask,
    SummaryAuditLog,
    UserProfile,
)


class ConversationMessageInline(admin.TabularInline):
    model = ConversationMessage
    extra = 0


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ("id", "customer_id", "agent", "status", "created_at")
    list_filter = ("status",)
    inlines = [ConversationMessageInline]


class SummaryAuditLogInline(admin.TabularInline):
    model = SummaryAuditLog
    extra = 0
    readonly_fields = ("action", "actor", "snapshot", "created_at")
    can_delete = False


@admin.register(ConversationSummary)
class ConversationSummaryAdmin(admin.ModelAdmin):
    list_display = ("conversation", "status", "approved_by", "approved_at")
    list_filter = ("status",)
    inlines = [SummaryAuditLogInline]


@admin.register(FollowUpTask)
class FollowUpTaskAdmin(admin.ModelAdmin):
    list_display = ("conversation", "status", "auto_created", "created_at")
    list_filter = ("status", "auto_created")


admin.site.register(UserProfile)
