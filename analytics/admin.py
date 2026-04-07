from django.contrib import admin
from .models import Project, PageView, Event, Report, AuditLog, UserPreference, SavedView


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ["name", "slug", "owner", "created_at"]
    prepopulated_fields = {"slug": ("name",)}
    list_filter = ["created_at"]
    search_fields = ["name"]


@admin.register(PageView)
class PageViewAdmin(admin.ModelAdmin):
    list_display = ["url", "project", "country", "device_type", "timestamp"]
    list_filter = ["device_type", "country", "timestamp", "project"]
    search_fields = ["url", "referrer"]


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ["name", "project", "timestamp"]
    list_filter = ["name", "timestamp", "project"]
    search_fields = ["name"]


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ["title", "project", "chart_type", "date_range_start", "date_range_end", "created_at"]
    list_filter = ["chart_type", "created_at", "project"]
    search_fields = ["title", "description"]


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ["user", "action", "ip_address", "project", "timestamp"]
    list_filter = ["action", "timestamp", "project"]
    search_fields = ["user__username", "detail"]
    readonly_fields = ["user", "action", "detail", "ip_address", "project", "timestamp"]
    date_hierarchy = "timestamp"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(UserPreference)
class UserPreferenceAdmin(admin.ModelAdmin):
    list_display = ["user", "theme", "default_date_range", "compact_mode", "updated_at"]
    list_filter = ["theme", "default_date_range", "compact_mode"]
    search_fields = ["user__username"]
    raw_id_fields = ["user", "favorite_project"]


@admin.register(SavedView)
class SavedViewAdmin(admin.ModelAdmin):
    list_display = ["name", "user", "project", "layout", "date_range_preset", "is_default", "created_at"]
    list_filter = ["layout", "is_default", "created_at"]
    search_fields = ["name", "user__username"]
    raw_id_fields = ["user", "project"]
