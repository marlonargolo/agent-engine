from django.contrib import admin

from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("requested_at", "user", "tool", "operation", "status", "error_code")
    list_filter = ("tool", "status")
    readonly_fields = [f.name for f in AuditLog._meta.fields]
