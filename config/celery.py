"""
Configuração do Celery (§20 Scheduler, §33).

Etapa 1 apenas prepara a integração; tarefas periódicas concretas
(lembretes, rotinas, EventEngine) entram na Etapa 9.
"""
import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

app = Celery("agente_pessoal")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
