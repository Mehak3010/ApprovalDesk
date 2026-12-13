from django.contrib import admin

from .models import AuditLog, Document, Request


class DocumentInline(admin.TabularInline):
    model = Document
    extra = 0
    fields = ("file", "original_name", "parse_status", "job_id")
    readonly_fields = ("parse_status", "job_id")


@admin.register(Request)
class RequestAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "requester", "department", "status", "amount", "created_at")
    list_filter = ("status", "department", "request_type")
    search_fields = ("title", "requester__username")
    inlines = [DocumentInline]
    readonly_fields = ("created_at", "updated_at")


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("id", "request", "original_name", "parse_status", "job_id", "uploaded_at")
    list_filter = ("parse_status",)
    search_fields = ("original_name",)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("id", "request", "actor", "action", "from_status", "to_status", "timestamp")
    list_filter = ("action",)
    search_fields = ("request__title", "actor__username")

    def has_add_permission(self, request):
        # The audit log is append-only and written by the app, never by hand.
        return False

    def has_change_permission(self, request, obj=None):
        return False
