from django.apps import AppConfig


class IntegrationsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'integrations'

    def ready(self):
        # Registro automático de adapters no ToolRegistry central (§28, §48).
        # Novas integrações só precisam se registrar aqui — o AgentEngine
        # nunca precisa ser alterado.
        from core.tool_registry import registry
        from integrations.calendar.adapter import CalendarAdapter
        from integrations.gmail.adapter import GmailAdapter
        from integrations.slack.adapter import SlackAdapter

        registry.register(CalendarAdapter())
        registry.register(GmailAdapter())
        registry.register(SlackAdapter())
