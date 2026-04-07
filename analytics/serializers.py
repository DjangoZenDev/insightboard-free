from rest_framework import serializers
from .models import Project, PageView, Event, Report, AuditLog, UserPreference, SavedView


class ProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = ["id", "name", "slug", "created_at"]
        read_only_fields = ["slug", "created_at"]


class PageViewSerializer(serializers.ModelSerializer):
    class Meta:
        model = PageView
        fields = ["id", "project", "url", "referrer", "country", "device_type", "timestamp"]


class EventSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = ["id", "project", "name", "properties", "timestamp"]


class ReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = Report
        fields = [
            "id", "project", "title", "description",
            "chart_type", "date_range_start", "date_range_end", "created_at",
        ]
        read_only_fields = ["created_at"]


class AuditLogSerializer(serializers.ModelSerializer):
    action_display = serializers.CharField(source="get_action_display", read_only=True)
    project_name = serializers.CharField(source="project.name", read_only=True, default="")

    class Meta:
        model = AuditLog
        fields = [
            "id", "user", "action", "action_display", "detail",
            "ip_address", "project", "project_name", "timestamp",
        ]
        read_only_fields = [
            "id", "user", "action", "detail", "ip_address",
            "project", "timestamp",
        ]


class UserPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserPreference
        fields = [
            "id", "user", "default_date_range", "favorite_project",
            "compact_mode", "visible_widgets", "theme",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "user", "created_at", "updated_at"]


class SavedViewSerializer(serializers.ModelSerializer):
    project_name = serializers.CharField(source="project.name", read_only=True, default="")

    class Meta:
        model = SavedView
        fields = [
            "id", "user", "name", "project", "project_name",
            "date_range_preset", "date_start", "date_end",
            "filters", "layout", "is_default", "created_at",
        ]
        read_only_fields = ["id", "user", "created_at"]
