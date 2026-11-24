from django.contrib import admin

from .models import CampaignTemplate, Simulation


@admin.register(CampaignTemplate)
class TplAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "is_public")
    list_filter = ("is_public",)
    search_fields = ("name",)


@admin.register(Simulation)
class SimAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "status", "default_concentration", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("user__email", "user__first_name", "user__last_name", "enzymes", "primers")
    readonly_fields = ("created_at",)
    filter_horizontal = ("collections", "mapping_tables")
