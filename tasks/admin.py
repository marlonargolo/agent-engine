from django.contrib import admin

from .models import Task, TaskExecution


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("intent", "user", "status", "created_at")


@admin.register(TaskExecution)
class TaskExecutionAdmin(admin.ModelAdmin):
    list_display = ("tool", "task", "status", "created_at")
