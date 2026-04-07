from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .api import (
    ProjectViewSet, PageViewViewSet, EventViewSet, ReportViewSet,
    AuditLogViewSet, SavedViewViewSet,
)

router = DefaultRouter()
router.register(r"projects", ProjectViewSet, basename="project")
router.register(r"pageviews", PageViewViewSet, basename="pageview")
router.register(r"events", EventViewSet, basename="event")
router.register(r"reports", ReportViewSet, basename="report")
router.register(r"audit-logs", AuditLogViewSet, basename="auditlog")
router.register(r"saved-views", SavedViewViewSet, basename="savedview")

urlpatterns = [
    path("", include(router.urls)),
]
