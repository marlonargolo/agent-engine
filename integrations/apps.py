from django.apps import AppConfig


class IntegrationsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'integrations'

    def ready(self):
        from core.tool_registry import registry
        from integrations.calendar.adapter import CalendarAdapter
        from integrations.claude_provider.adapter import ClaudeProvider
        from integrations.gmail.adapter import GmailAdapter
        from integrations.slack.adapter import SlackAdapter
        from integrations.whatsapp.adapter import WhatsAppAdapter

        registry.register(CalendarAdapter())
        registry.register(ClaudeProvider())
        registry.register(GmailAdapter())
        registry.register(SlackAdapter())
        registry.register(WhatsAppAdapter())