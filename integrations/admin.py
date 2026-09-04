from django.contrib import admin

from .models import OAuthToken


@admin.register(OAuthToken)
class OAuthTokenAdmin(admin.ModelAdmin):
    # Nunca exibir os campos criptografados brutos nem os valores decifrados no admin.
    list_display = ("integration", "expires_at", "created_at")
    readonly_fields = ("access_token_encrypted", "refresh_token_encrypted")
