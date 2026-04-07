import django_filters
from .models import PageView, Event, AuditLog


class PageViewFilter(django_filters.FilterSet):
    date_from = django_filters.DateTimeFilter(field_name="timestamp", lookup_expr="gte")
    date_to = django_filters.DateTimeFilter(field_name="timestamp", lookup_expr="lte")
    country = django_filters.CharFilter(field_name="country", lookup_expr="iexact")
    device = django_filters.CharFilter(field_name="device_type", lookup_expr="iexact")

    class Meta:
        model = PageView
        fields = ["project", "country", "device_type"]


class EventFilter(django_filters.FilterSet):
    date_from = django_filters.DateTimeFilter(field_name="timestamp", lookup_expr="gte")
    date_to = django_filters.DateTimeFilter(field_name="timestamp", lookup_expr="lte")
    name = django_filters.CharFilter(field_name="name", lookup_expr="icontains")

    class Meta:
        model = Event
        fields = ["project", "name"]


class AuditLogFilter(django_filters.FilterSet):
    action = django_filters.CharFilter(field_name="action", lookup_expr="exact")
    date_from = django_filters.DateTimeFilter(field_name="timestamp", lookup_expr="gte")
    date_to = django_filters.DateTimeFilter(field_name="timestamp", lookup_expr="lte")

    class Meta:
        model = AuditLog
        fields = ["action"]
