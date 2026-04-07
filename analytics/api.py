from rest_framework import viewsets, mixins
from .models import Project, PageView, Event, Report, AuditLog, SavedView
from .serializers import (
    ProjectSerializer, PageViewSerializer, EventSerializer, ReportSerializer,
    AuditLogSerializer, SavedViewSerializer,
)
from .filters import PageViewFilter, EventFilter, AuditLogFilter


class ProjectViewSet(viewsets.ModelViewSet):
    serializer_class = ProjectSerializer

    def get_queryset(self):
        return Project.objects.filter(owner=self.request.user)

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)


class PageViewViewSet(viewsets.ModelViewSet):
    serializer_class = PageViewSerializer
    filterset_class = PageViewFilter

    def get_queryset(self):
        return PageView.objects.filter(project__owner=self.request.user)


class EventViewSet(viewsets.ModelViewSet):
    serializer_class = EventSerializer
    filterset_class = EventFilter

    def get_queryset(self):
        return Event.objects.filter(project__owner=self.request.user)


class ReportViewSet(viewsets.ModelViewSet):
    serializer_class = ReportSerializer

    def get_queryset(self):
        return Report.objects.filter(project__owner=self.request.user)


class AuditLogViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Read-only viewset for audit logs, filtered to the requesting user."""
    serializer_class = AuditLogSerializer
    filterset_class = AuditLogFilter

    def get_queryset(self):
        return AuditLog.objects.filter(user=self.request.user).select_related("project")


class SavedViewViewSet(viewsets.ModelViewSet):
    serializer_class = SavedViewSerializer

    def get_queryset(self):
        return SavedView.objects.filter(user=self.request.user).select_related("project")

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)
