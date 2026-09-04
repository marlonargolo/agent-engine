from django.contrib import admin

from .models import Conversation, CredentialReference, Integration, Message, User

admin.site.register(User)
admin.site.register(Conversation)
admin.site.register(Message)
admin.site.register(Integration)
admin.site.register(CredentialReference)
