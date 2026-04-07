import csv
import io
import json
import datetime as dt
from collections import defaultdict
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.db.models.functions import TruncDate, ExtractHour, ExtractWeekDay
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from .audit import log_action
from .models import (
    Project, PageView, Event, Report,
    AuditLog, UserPreference, SavedView, DEFAULT_WIDGETS,
)


# ---------------------------------------------------------------------------
# Helper utilities
# ---------------------------------------------------------------------------

def _make_datetimes(date_start, date_end):
    """Convert date objects to timezone-aware datetime boundaries."""
    start_datetime = timezone.datetime.combine(
        date_start, timezone.datetime.min.time(), tzinfo=dt.timezone.utc
    )
    end_datetime = timezone.datetime.combine(
        date_end, timezone.datetime.max.time(), tzinfo=dt.timezone.utc
    )
    return start_datetime, end_datetime


def _get_date_range(request):
    """
    Enhanced date range extraction.

    Accepts a ``preset`` query param (today / 7d / 30d / 90d / custom).
    Falls back to the user's saved preference when no preset is given.
    Returns (date_start, date_end, preset_label, previous_start, previous_end).
    """
    today = timezone.now().date()

    # Determine the preset to use
    preset = request.GET.get("preset", "")
    if not preset:
        # Try to read user preference
        if hasattr(request, "user") and request.user.is_authenticated:
            try:
                prefs = request.user.preferences
                preset = prefs.default_date_range
            except UserPreference.DoesNotExist:
                preset = "30d"
        else:
            preset = "30d"

    preset_map = {
        "today": (0, "Today"),
        "7d": (7, "Last 7 Days"),
        "30d": (30, "Last 30 Days"),
        "90d": (90, "Last 90 Days"),
    }

    if preset in preset_map:
        days, preset_label = preset_map[preset]
        date_end = today
        date_start = today - timedelta(days=days)
    elif preset == "custom":
        preset_label = "Custom Range"
        try:
            start_str = request.GET.get("start", "")
            end_str = request.GET.get("end", "")
            if start_str:
                parts = start_str.split("-")
                date_start = dt.date(int(parts[0]), int(parts[1]), int(parts[2]))
            else:
                date_start = today - timedelta(days=30)
            if end_str:
                parts = end_str.split("-")
                date_end = dt.date(int(parts[0]), int(parts[1]), int(parts[2]))
            else:
                date_end = today
        except (ValueError, IndexError):
            date_start = today - timedelta(days=30)
            date_end = today
    else:
        # Fallback: try raw start/end params (backward compat)
        preset_label = "Last 30 Days"
        try:
            start_str = request.GET.get("start", "")
            end_str = request.GET.get("end", "")
            if start_str:
                parts = start_str.split("-")
                date_start = dt.date(int(parts[0]), int(parts[1]), int(parts[2]))
            else:
                date_start = today - timedelta(days=30)
            if end_str:
                parts = end_str.split("-")
                date_end = dt.date(int(parts[0]), int(parts[1]), int(parts[2]))
            else:
                date_end = today
        except (ValueError, IndexError):
            date_start = today - timedelta(days=30)
            date_end = today

    # Compute the previous comparison period (same length, immediately before)
    period_length = (date_end - date_start).days
    previous_end = date_start - timedelta(days=1)
    previous_start = previous_end - timedelta(days=period_length)

    return date_start, date_end, preset_label, previous_start, previous_end


def _get_user_projects(user):
    """Get projects for the current user, or all if superuser."""
    if user.is_superuser:
        return Project.objects.all()
    return Project.objects.filter(owner=user)


def _compute_delta(current, previous):
    """
    Compute the comparison delta between current and previous values.
    Returns a dict with value, previous, delta_pct, direction (up/down/flat).
    """
    if previous and previous > 0:
        delta_pct = round(((current - previous) / previous) * 100, 1)
    elif current > 0:
        delta_pct = 100.0
    else:
        delta_pct = 0.0

    if delta_pct > 0:
        direction = "up"
    elif delta_pct < 0:
        direction = "down"
    else:
        direction = "flat"

    return {
        "value": current,
        "previous": previous,
        "delta_pct": delta_pct,
        "direction": direction,
    }


def _calculate_bounce_rate(project, start_datetime, end_datetime):
    """
    Calculate bounce rate as the percentage of sessions with only a single page view.
    Approximation: group pageviews by (url) and count URLs that were only visited once
    in a given session window. Simple approach: ratio of unique URLs visited only once
    vs total unique URLs.
    """
    total_views = PageView.objects.filter(
        project=project,
        timestamp__gte=start_datetime,
        timestamp__lte=end_datetime,
    ).count()

    if total_views == 0:
        return 0.0

    # Count URLs that appear exactly once (single-page visits)
    single_page_visits = (
        PageView.objects.filter(
            project=project,
            timestamp__gte=start_datetime,
            timestamp__lte=end_datetime,
        )
        .values("url")
        .annotate(visit_count=Count("id"))
        .filter(visit_count=1)
        .count()
    )

    total_unique_urls = (
        PageView.objects.filter(
            project=project,
            timestamp__gte=start_datetime,
            timestamp__lte=end_datetime,
        )
        .values("url")
        .distinct()
        .count()
    )

    if total_unique_urls == 0:
        return 0.0

    return round((single_page_visits / total_unique_urls) * 100, 1)


def _calculate_avg_session(project, start_datetime, end_datetime):
    """
    Calculate a rough average session duration string.
    Uses the spread between first and last pageview per URL as a proxy.
    """
    from django.db.models import Min, Max

    stats = (
        PageView.objects.filter(
            project=project,
            timestamp__gte=start_datetime,
            timestamp__lte=end_datetime,
        )
        .aggregate(first=Min("timestamp"), last=Max("timestamp"))
    )

    if not stats["first"] or not stats["last"]:
        return "0m 0s"

    total_seconds = (stats["last"] - stats["first"]).total_seconds()
    total_views = PageView.objects.filter(
        project=project,
        timestamp__gte=start_datetime,
        timestamp__lte=end_datetime,
    ).count()

    if total_views <= 1:
        return "0m 0s"

    avg_seconds = total_seconds / max(total_views, 1)
    minutes = int(avg_seconds // 60)
    seconds = int(avg_seconds % 60)
    return f"{minutes}m {seconds}s"


# ---------------------------------------------------------------------------
# Existing views (modified)
# ---------------------------------------------------------------------------

@login_required
def analytics_dashboard(request):
    """Main dashboard showing project selector and overview stats."""
    projects = _get_user_projects(request.user)
    date_start, date_end, preset_label, prev_start, prev_end = _get_date_range(request)

    start_dt, end_dt = _make_datetimes(date_start, date_end)
    prev_start_dt, prev_end_dt = _make_datetimes(prev_start, prev_end)

    layout = request.GET.get("layout", "overview")

    # Current period stats
    total_views = PageView.objects.filter(
        project__in=projects, timestamp__gte=start_dt, timestamp__lte=end_dt,
    ).count()
    unique_pages = PageView.objects.filter(
        project__in=projects, timestamp__gte=start_dt, timestamp__lte=end_dt,
    ).values("url").distinct().count()
    total_events = Event.objects.filter(
        project__in=projects, timestamp__gte=start_dt, timestamp__lte=end_dt,
    ).count()

    # Previous period stats
    prev_views = PageView.objects.filter(
        project__in=projects, timestamp__gte=prev_start_dt, timestamp__lte=prev_end_dt,
    ).count()
    prev_pages = PageView.objects.filter(
        project__in=projects, timestamp__gte=prev_start_dt, timestamp__lte=prev_end_dt,
    ).values("url").distinct().count()
    prev_events = Event.objects.filter(
        project__in=projects, timestamp__gte=prev_start_dt, timestamp__lte=prev_end_dt,
    ).count()

    log_action(request, "view_dashboard", detail=f"layout={layout}")

    context = {
        "projects": projects,
        "total_views": total_views,
        "unique_pages": unique_pages,
        "total_events": total_events,
        "views_delta": _compute_delta(total_views, prev_views),
        "pages_delta": _compute_delta(unique_pages, prev_pages),
        "events_delta": _compute_delta(total_events, prev_events),
        "date_start": date_start.isoformat(),
        "date_end": date_end.isoformat(),
        "preset_label": preset_label,
        "layout": layout,
    }
    return render(request, "analytics/dashboard.html", context)


@login_required
def project_detail(request, slug):
    """Project-specific analytics with date range filtering."""
    projects = _get_user_projects(request.user)
    project = get_object_or_404(projects, slug=slug)
    date_start, date_end, preset_label, prev_start, prev_end = _get_date_range(request)

    start_dt, end_dt = _make_datetimes(date_start, date_end)
    prev_start_dt, prev_end_dt = _make_datetimes(prev_start, prev_end)

    # Current period
    total_views = PageView.objects.filter(
        project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
    ).count()
    unique_pages = PageView.objects.filter(
        project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
    ).values("url").distinct().count()
    total_events = Event.objects.filter(
        project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
    ).count()

    # Previous period
    prev_views = PageView.objects.filter(
        project=project, timestamp__gte=prev_start_dt, timestamp__lte=prev_end_dt,
    ).count()
    prev_pages = PageView.objects.filter(
        project=project, timestamp__gte=prev_start_dt, timestamp__lte=prev_end_dt,
    ).values("url").distinct().count()
    prev_events = Event.objects.filter(
        project=project, timestamp__gte=prev_start_dt, timestamp__lte=prev_end_dt,
    ).count()

    bounce_rate = _calculate_bounce_rate(project, start_dt, end_dt)
    avg_session = _calculate_avg_session(project, start_dt, end_dt)

    device_breakdown = list(
        PageView.objects.filter(
            project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
        )
        .values("device_type")
        .annotate(count=Count("id"))
        .order_by("-count")
    )

    country_breakdown = list(
        PageView.objects.filter(
            project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
        )
        .values("country")
        .annotate(count=Count("id"))
        .order_by("-count")[:10]
    )

    log_action(request, "view_project", detail=project.name, project=project)

    context = {
        "project": project,
        "projects": projects,
        "total_views": total_views,
        "unique_pages": unique_pages,
        "total_events": total_events,
        "views_delta": _compute_delta(total_views, prev_views),
        "pages_delta": _compute_delta(unique_pages, prev_pages),
        "events_delta": _compute_delta(total_events, prev_events),
        "bounce_rate": bounce_rate,
        "avg_session": avg_session,
        "device_breakdown": device_breakdown,
        "country_breakdown": country_breakdown,
        "date_start": date_start.isoformat(),
        "date_end": date_end.isoformat(),
        "preset_label": preset_label,
        "prev_start": prev_start.isoformat(),
        "prev_end": prev_end.isoformat(),
    }
    return render(request, "analytics/project_detail.html", context)


@login_required
def pageviews_chart(request, slug):
    """HTMX partial returning chart data for pageviews over time."""
    projects = _get_user_projects(request.user)
    project = get_object_or_404(projects, slug=slug)
    date_start, date_end, preset_label, prev_start, prev_end = _get_date_range(request)

    start_dt, end_dt = _make_datetimes(date_start, date_end)

    daily_views = (
        PageView.objects.filter(
            project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
        )
        .annotate(date=TruncDate("timestamp"))
        .values("date")
        .annotate(count=Count("id"))
        .order_by("date")
    )

    labels = [entry["date"].strftime("%b %d") for entry in daily_views]
    data = [entry["count"] for entry in daily_views]

    compare = request.GET.get("compare", "")
    compare_labels = []
    compare_data = []

    if compare == "1":
        prev_start_dt, prev_end_dt = _make_datetimes(prev_start, prev_end)
        prev_daily_views = (
            PageView.objects.filter(
                project=project, timestamp__gte=prev_start_dt, timestamp__lte=prev_end_dt,
            )
            .annotate(date=TruncDate("timestamp"))
            .values("date")
            .annotate(count=Count("id"))
            .order_by("date")
        )
        compare_labels = [entry["date"].strftime("%b %d") for entry in prev_daily_views]
        compare_data = [entry["count"] for entry in prev_daily_views]

    context = {
        "labels": labels,
        "data": data,
        "labels_json": json.dumps(labels),
        "data_json": json.dumps(data),
        "compare_labels": compare_labels,
        "compare_data": compare_data,
        "compare_labels_json": json.dumps(compare_labels),
        "compare_data_json": json.dumps(compare_data),
        "project": project,
        "has_comparison": compare == "1",
    }

    if request.headers.get("HX-Request"):
        return render(request, "analytics/partials/pageviews_chart.html", context)
    return JsonResponse({
        "labels": labels,
        "data": data,
        "compare_labels": compare_labels,
        "compare_data": compare_data,
    })


@login_required
def top_pages(request, slug):
    """HTMX partial for top pages table."""
    projects = _get_user_projects(request.user)
    project = get_object_or_404(projects, slug=slug)
    date_start, date_end, preset_label, prev_start, prev_end = _get_date_range(request)

    start_dt, end_dt = _make_datetimes(date_start, date_end)

    sort_by = request.GET.get("sort", "-count")
    pages = (
        PageView.objects.filter(
            project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
        )
        .values("url")
        .annotate(count=Count("id"))
        .order_by(sort_by)[:20]
    )

    total_views = PageView.objects.filter(
        project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
    ).count()

    pages_list = []
    for page in pages:
        pct = round((page["count"] / total_views * 100), 1) if total_views > 0 else 0
        pages_list.append({
            "url": page["url"],
            "count": page["count"],
            "percentage": pct,
        })

    context = {
        "pages": pages_list,
        "project": project,
        "date_start": date_start.isoformat(),
        "date_end": date_end.isoformat(),
    }
    return render(request, "analytics/partials/top_pages.html", context)


@login_required
def events_list(request, slug):
    """HTMX partial with event stream."""
    projects = _get_user_projects(request.user)
    project = get_object_or_404(projects, slug=slug)
    date_start, date_end, preset_label, prev_start, prev_end = _get_date_range(request)

    start_dt, end_dt = _make_datetimes(date_start, date_end)

    events = Event.objects.filter(
        project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
    )[:50]

    context = {
        "events": events,
        "project": project,
    }
    return render(request, "analytics/partials/events_list.html", context)


@login_required
def stats_cards(request, slug):
    """HTMX partial for stats cards with real deltas."""
    projects = _get_user_projects(request.user)
    project = get_object_or_404(projects, slug=slug)
    date_start, date_end, preset_label, prev_start, prev_end = _get_date_range(request)

    start_dt, end_dt = _make_datetimes(date_start, date_end)
    prev_start_dt, prev_end_dt = _make_datetimes(prev_start, prev_end)

    # Current period
    total_views = PageView.objects.filter(
        project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
    ).count()
    unique_pages = PageView.objects.filter(
        project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
    ).values("url").distinct().count()
    total_events = Event.objects.filter(
        project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
    ).count()

    # Previous period
    prev_views = PageView.objects.filter(
        project=project, timestamp__gte=prev_start_dt, timestamp__lte=prev_end_dt,
    ).count()
    prev_pages = PageView.objects.filter(
        project=project, timestamp__gte=prev_start_dt, timestamp__lte=prev_end_dt,
    ).values("url").distinct().count()
    prev_events = Event.objects.filter(
        project=project, timestamp__gte=prev_start_dt, timestamp__lte=prev_end_dt,
    ).count()

    bounce_rate = _calculate_bounce_rate(project, start_dt, end_dt)
    prev_bounce_rate = _calculate_bounce_rate(project, prev_start_dt, prev_end_dt)
    avg_session = _calculate_avg_session(project, start_dt, end_dt)

    context = {
        "total_views": total_views,
        "unique_pages": unique_pages,
        "total_events": total_events,
        "views_delta": _compute_delta(total_views, prev_views),
        "pages_delta": _compute_delta(unique_pages, prev_pages),
        "events_delta": _compute_delta(total_events, prev_events),
        "bounce_rate": bounce_rate,
        "bounce_delta": _compute_delta(bounce_rate, prev_bounce_rate),
        "avg_session": avg_session,
        "project": project,
    }
    return render(request, "analytics/partials/stats_cards.html", context)


@login_required
def export_csv(request, slug):
    """CSV export view for analytics data."""
    projects = _get_user_projects(request.user)
    project = get_object_or_404(projects, slug=slug)
    date_start, date_end, preset_label, prev_start, prev_end = _get_date_range(request)

    start_dt, end_dt = _make_datetimes(date_start, date_end)

    export_type = request.GET.get("type", "pageviews")

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = (
        f'attachment; filename="{project.slug}-{export_type}-{date_start}-{date_end}.csv"'
    )

    writer = csv.writer(response)

    if export_type == "pageviews":
        writer.writerow(["URL", "Referrer", "Country", "Device", "Timestamp"])
        pageviews = PageView.objects.filter(
            project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
        )
        for pv in pageviews:
            writer.writerow([pv.url, pv.referrer, pv.country, pv.device_type, pv.timestamp.isoformat()])
    else:
        writer.writerow(["Event Name", "Properties", "Timestamp"])
        events = Event.objects.filter(
            project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
        )
        for ev in events:
            writer.writerow([ev.name, str(ev.properties), ev.timestamp.isoformat()])

    log_action(request, "export_csv", detail=f"{export_type} for {project.name}", project=project)

    return response


@login_required
def date_filter(request, slug):
    """HTMX handler for date range changes - reloads all partials."""
    return project_detail(request, slug)


@login_required
def pages_overview(request):
    """Overview of all pages across projects."""
    projects = _get_user_projects(request.user)
    date_start, date_end, preset_label, prev_start, prev_end = _get_date_range(request)
    start_dt, end_dt = _make_datetimes(date_start, date_end)

    top_pages = (
        PageView.objects.filter(
            project__in=projects, timestamp__gte=start_dt, timestamp__lte=end_dt,
        )
        .values("url")
        .annotate(views=Count("id"))
        .order_by("-views")[:30]
    )
    context = {
        "projects": projects,
        "top_pages": top_pages,
        "date_start": date_start.isoformat(),
        "date_end": date_end.isoformat(),
    }
    return render(request, "analytics/pages.html", context)


@login_required
def events_overview(request):
    """Overview of all events across projects."""
    projects = _get_user_projects(request.user)
    date_start, date_end, preset_label, prev_start, prev_end = _get_date_range(request)
    start_dt, end_dt = _make_datetimes(date_start, date_end)

    event_summary = (
        Event.objects.filter(
            project__in=projects, timestamp__gte=start_dt, timestamp__lte=end_dt,
        )
        .values("name")
        .annotate(count=Count("id"))
        .order_by("-count")[:30]
    )
    recent_events = (
        Event.objects.filter(
            project__in=projects, timestamp__gte=start_dt, timestamp__lte=end_dt,
        )
        .select_related("project")
        .order_by("-timestamp")[:50]
    )
    context = {
        "projects": projects,
        "event_summary": event_summary,
        "recent_events": recent_events,
        "date_start": date_start.isoformat(),
        "date_end": date_end.isoformat(),
    }
    return render(request, "analytics/events.html", context)


@login_required
def reports_overview(request):
    """Reports overview page."""
    projects = _get_user_projects(request.user)
    context = {"projects": projects}
    return render(request, "analytics/reports.html", context)


@login_required
def settings_view(request):
    """Account settings page with user preferences."""
    projects = _get_user_projects(request.user)

    # Ensure preferences exist
    try:
        prefs = request.user.preferences
    except UserPreference.DoesNotExist:
        prefs = UserPreference.objects.create(
            user=request.user,
            visible_widgets=DEFAULT_WIDGETS,
        )

    if request.method == "POST":
        # User profile fields
        request.user.first_name = request.POST.get("first_name", "")
        request.user.last_name = request.POST.get("last_name", "")
        request.user.email = request.POST.get("email", "")
        request.user.save()

        # Preference fields
        prefs.theme = request.POST.get("theme", prefs.theme)
        prefs.default_date_range = request.POST.get("default_date_range", prefs.default_date_range)
        prefs.compact_mode = request.POST.get("compact_mode") == "on"

        # Visible widgets (checkboxes)
        widgets = request.POST.getlist("visible_widgets")
        if widgets:
            prefs.visible_widgets = widgets
        else:
            prefs.visible_widgets = DEFAULT_WIDGETS

        # Favorite project
        fav_project_id = request.POST.get("favorite_project", "")
        if fav_project_id:
            try:
                prefs.favorite_project = Project.objects.get(id=int(fav_project_id))
            except (Project.DoesNotExist, ValueError):
                prefs.favorite_project = None
        else:
            prefs.favorite_project = None

        prefs.save()
        log_action(request, "change_settings", detail="Updated account settings and preferences")
        messages.success(request, "Settings updated successfully.")

    context = {
        "projects": projects,
        "prefs": prefs,
        "date_range_choices": UserPreference.DATE_RANGE_CHOICES,
        "theme_choices": UserPreference.THEME_CHOICES,
        "all_widgets": DEFAULT_WIDGETS,
    }
    return render(request, "analytics/settings.html", context)


# ---------------------------------------------------------------------------
# New views
# ---------------------------------------------------------------------------

@login_required
def chart_data(request, slug, chart_type):
    """Returns HTMX partial for various chart types."""
    projects = _get_user_projects(request.user)
    project = get_object_or_404(projects, slug=slug)
    date_start, date_end, preset_label, prev_start, prev_end = _get_date_range(request)
    start_dt, end_dt = _make_datetimes(date_start, date_end)

    context = {"project": project, "chart_type": chart_type}

    if chart_type == "bar":
        # Top pages bar chart
        top = (
            PageView.objects.filter(
                project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
            )
            .values("url")
            .annotate(count=Count("id"))
            .order_by("-count")[:10]
        )
        labels = [entry["url"] for entry in top]
        data = [entry["count"] for entry in top]
        context.update({
            "labels": labels,
            "data": data,
            "labels_json": json.dumps(labels),
            "data_json": json.dumps(data),
            "chart_title": "Top Pages",
        })

    elif chart_type == "pie":
        # Device breakdown
        devices = (
            PageView.objects.filter(
                project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
            )
            .values("device_type")
            .annotate(count=Count("id"))
            .order_by("-count")
        )
        labels = [entry["device_type"] or "Unknown" for entry in devices]
        data = [entry["count"] for entry in devices]
        context.update({
            "labels": labels,
            "data": data,
            "labels_json": json.dumps(labels),
            "data_json": json.dumps(data),
            "chart_title": "Device Breakdown",
        })

    elif chart_type == "donut":
        # Country breakdown
        countries = (
            PageView.objects.filter(
                project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
            )
            .values("country")
            .annotate(count=Count("id"))
            .order_by("-count")[:10]
        )
        labels = [entry["country"] or "Unknown" for entry in countries]
        data = [entry["count"] for entry in countries]
        context.update({
            "labels": labels,
            "data": data,
            "labels_json": json.dumps(labels),
            "data_json": json.dumps(data),
            "chart_title": "Country Breakdown",
        })

    elif chart_type == "area":
        # Pageviews as filled area chart
        daily_views = (
            PageView.objects.filter(
                project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
            )
            .annotate(date=TruncDate("timestamp"))
            .values("date")
            .annotate(count=Count("id"))
            .order_by("date")
        )
        labels = [entry["date"].strftime("%b %d") for entry in daily_views]
        data = [entry["count"] for entry in daily_views]
        context.update({
            "labels": labels,
            "data": data,
            "labels_json": json.dumps(labels),
            "data_json": json.dumps(data),
            "chart_title": "Pageviews Over Time",
        })

    elif chart_type == "funnel":
        # Event conversion funnel: signup_started -> signup_completed -> login
        funnel_steps = ["signup_started", "signup_completed", "login"]
        funnel_data = []
        for step_name in funnel_steps:
            count = Event.objects.filter(
                project=project,
                name=step_name,
                timestamp__gte=start_dt,
                timestamp__lte=end_dt,
            ).count()
            funnel_data.append({"step": step_name, "count": count})

        # Calculate conversion rates between steps
        for i in range(1, len(funnel_data)):
            prev_count = funnel_data[i - 1]["count"]
            if prev_count > 0:
                funnel_data[i]["conversion_rate"] = round(
                    (funnel_data[i]["count"] / prev_count) * 100, 1
                )
            else:
                funnel_data[i]["conversion_rate"] = 0.0
        if funnel_data:
            funnel_data[0]["conversion_rate"] = 100.0

        labels = [step["step"] for step in funnel_data]
        data = [step["count"] for step in funnel_data]
        context.update({
            "labels": labels,
            "data": data,
            "labels_json": json.dumps(labels),
            "data_json": json.dumps(data),
            "funnel_data": funnel_data,
            "chart_title": "Conversion Funnel",
        })

    return render(request, "analytics/partials/_chart_bar.html", context)


@login_required
def heatmap_data(request, slug):
    """Returns partial with 7x24 hourly pageview density matrix."""
    projects = _get_user_projects(request.user)
    project = get_object_or_404(projects, slug=slug)
    date_start, date_end, preset_label, prev_start, prev_end = _get_date_range(request)
    start_dt, end_dt = _make_datetimes(date_start, date_end)

    # Build a 7 (days of week) x 24 (hours) matrix
    raw = (
        PageView.objects.filter(
            project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
        )
        .annotate(
            weekday=ExtractWeekDay("timestamp"),
            hour=ExtractHour("timestamp"),
        )
        .values("weekday", "hour")
        .annotate(count=Count("id"))
    )

    # Initialize 7x24 matrix (weekday 1=Sunday in Django)
    matrix = [[0] * 24 for _ in range(7)]
    max_value = 0
    for entry in raw:
        # Django ExtractWeekDay: 1=Sunday, 2=Monday, ..., 7=Saturday
        day_index = entry["weekday"] - 1  # 0=Sunday, 6=Saturday
        hour = entry["hour"]
        matrix[day_index][hour] = entry["count"]
        if entry["count"] > max_value:
            max_value = entry["count"]

    day_labels = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    hour_labels = [f"{h:02d}:00" for h in range(24)]

    context = {
        "project": project,
        "matrix": matrix,
        "matrix_json": json.dumps(matrix),
        "day_labels": day_labels,
        "hour_labels": hour_labels,
        "max_value": max_value,
    }
    return render(request, "analytics/partials/_heatmap.html", context)


@login_required
def drilldown_metric(request, slug, metric):
    """
    Detailed drilldown for a specific metric.
    metric is one of: views, pages, events, countries, devices, referrers.
    """
    projects = _get_user_projects(request.user)
    project = get_object_or_404(projects, slug=slug)
    date_start, date_end, preset_label, prev_start, prev_end = _get_date_range(request)
    start_dt, end_dt = _make_datetimes(date_start, date_end)

    log_action(request, "drilldown", detail=f"{metric} for {project.name}", project=project)

    context = {"project": project, "metric": metric, "date_start": date_start, "date_end": date_end}

    if metric == "views":
        daily_views = (
            PageView.objects.filter(
                project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
            )
            .annotate(date=TruncDate("timestamp"))
            .values("date")
            .annotate(count=Count("id"))
            .order_by("-count")
        )
        context["drilldown_data"] = list(daily_views)
        context["drilldown_title"] = "Pageviews by Day"

    elif metric == "pages":
        pages = (
            PageView.objects.filter(
                project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
            )
            .values("url")
            .annotate(count=Count("id"))
            .order_by("-count")[:50]
        )
        context["drilldown_data"] = list(pages)
        context["drilldown_title"] = "All Pages"

    elif metric == "events":
        events = (
            Event.objects.filter(
                project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
            )
            .values("name")
            .annotate(count=Count("id"))
            .order_by("-count")[:50]
        )
        context["drilldown_data"] = list(events)
        context["drilldown_title"] = "Events Breakdown"

    elif metric == "countries":
        countries = (
            PageView.objects.filter(
                project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
            )
            .values("country")
            .annotate(count=Count("id"))
            .order_by("-count")[:50]
        )
        context["drilldown_data"] = list(countries)
        context["drilldown_title"] = "Country Breakdown"

    elif metric == "devices":
        devices = (
            PageView.objects.filter(
                project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
            )
            .values("device_type")
            .annotate(count=Count("id"))
            .order_by("-count")
        )
        context["drilldown_data"] = list(devices)
        context["drilldown_title"] = "Device Breakdown"

    elif metric == "referrers":
        referrers = (
            PageView.objects.filter(
                project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
            )
            .exclude(referrer="")
            .values("referrer")
            .annotate(count=Count("id"))
            .order_by("-count")[:50]
        )
        context["drilldown_data"] = list(referrers)
        context["drilldown_title"] = "Top Referrers"
    else:
        context["drilldown_data"] = []
        context["drilldown_title"] = "Unknown Metric"

    return render(request, "analytics/partials/_drilldown_views.html", context)


@login_required
def audit_log_view(request):
    """Paginated audit log page."""
    logs = AuditLog.objects.filter(user=request.user).select_related("project")

    action_filter = request.GET.get("action", "")
    if action_filter:
        logs = logs.filter(action=action_filter)

    paginator = Paginator(logs, 25)
    page_number = request.GET.get("page", 1)
    page_obj = paginator.get_page(page_number)

    context = {
        "page_obj": page_obj,
        "action_choices": AuditLog.ACTION_CHOICES,
        "current_action": action_filter,
    }
    return render(request, "analytics/audit_log.html", context)


@login_required
def audit_log_partial(request):
    """HTMX partial for audit log table rows."""
    logs = AuditLog.objects.filter(user=request.user).select_related("project")

    action_filter = request.GET.get("action", "")
    if action_filter:
        logs = logs.filter(action=action_filter)

    paginator = Paginator(logs, 25)
    page_number = request.GET.get("page", 1)
    page_obj = paginator.get_page(page_number)

    context = {
        "page_obj": page_obj,
        "action_choices": AuditLog.ACTION_CHOICES,
        "current_action": action_filter,
    }
    return render(request, "analytics/partials/_audit_log_table.html", context)


@login_required
@require_POST
def save_view(request):
    """Save current dashboard view configuration."""
    name = request.POST.get("name", "Untitled View")
    layout = request.POST.get("layout", "overview")
    preset = request.POST.get("preset", "")
    project_id = request.POST.get("project_id", "")
    date_start = request.POST.get("date_start", "")
    date_end = request.POST.get("date_end", "")
    filters_raw = request.POST.get("filters", "{}")

    try:
        filters = json.loads(filters_raw)
    except (json.JSONDecodeError, TypeError):
        filters = {}

    project = None
    if project_id:
        try:
            project = Project.objects.get(id=int(project_id))
        except (Project.DoesNotExist, ValueError):
            pass

    saved = SavedView.objects.create(
        user=request.user,
        name=name,
        project=project,
        date_range_preset=preset,
        date_start=date_start if date_start else None,
        date_end=date_end if date_end else None,
        filters=filters,
        layout=layout,
    )

    log_action(request, "save_view", detail=f"Saved view: {name}")

    if request.headers.get("HX-Request"):
        return HttpResponse(
            f'<div class="alert alert-success">View "{name}" saved successfully.</div>',
            status=201,
        )
    return JsonResponse({"id": saved.id, "name": saved.name}, status=201)


@login_required
def load_view(request, pk):
    """Load a saved view by redirecting to dashboard with the saved params."""
    saved = get_object_or_404(SavedView, pk=pk, user=request.user)

    params = []
    if saved.layout:
        params.append(f"layout={saved.layout}")
    if saved.date_range_preset:
        params.append(f"preset={saved.date_range_preset}")
    if saved.date_start:
        params.append(f"start={saved.date_start.isoformat()}")
    if saved.date_end:
        params.append(f"end={saved.date_end.isoformat()}")

    base_url = "/"
    if saved.project:
        base_url = f"/project/{saved.project.slug}/"

    query_string = "&".join(params)
    redirect_url = f"{base_url}?{query_string}" if query_string else base_url
    return redirect(redirect_url)


@login_required
@require_POST
def delete_view(request, pk):
    """Delete a saved view."""
    saved = get_object_or_404(SavedView, pk=pk, user=request.user)
    saved.delete()
    return HttpResponse(status=204)


@login_required
def saved_views_list(request):
    """HTMX partial listing user's saved views."""
    views = SavedView.objects.filter(user=request.user).select_related("project")
    context = {"saved_views": views}
    return render(request, "analytics/partials/_saved_views_list.html", context)


@login_required
@require_POST
def toggle_preference(request):
    """Toggle an individual preference field via HTMX."""
    try:
        prefs = request.user.preferences
    except UserPreference.DoesNotExist:
        prefs = UserPreference.objects.create(
            user=request.user,
            visible_widgets=DEFAULT_WIDGETS,
        )

    field = request.POST.get("field", "")
    value = request.POST.get("value", "")

    if field == "compact_mode":
        prefs.compact_mode = not prefs.compact_mode
        prefs.save()
        return HttpResponse(str(prefs.compact_mode).lower())
    elif field == "theme":
        prefs.theme = "dark" if prefs.theme == "light" else "light"
        prefs.save()
        return HttpResponse(prefs.theme)
    elif field == "default_date_range" and value:
        prefs.default_date_range = value
        prefs.save()
        return HttpResponse(prefs.default_date_range)
    elif field == "visible_widgets" and value:
        widgets = prefs.visible_widgets or []
        if value in widgets:
            widgets.remove(value)
        else:
            widgets.append(value)
        prefs.visible_widgets = widgets
        prefs.save()
        return HttpResponse(json.dumps(prefs.visible_widgets), content_type="application/json")

    return HttpResponse("ok")


@login_required
def trends_dashboard(request):
    """Multi-project trends comparison page."""
    projects = _get_user_projects(request.user)
    date_start, date_end, preset_label, prev_start, prev_end = _get_date_range(request)
    start_dt, end_dt = _make_datetimes(date_start, date_end)

    # Build per-project trend data
    project_trends = []
    for project in projects:
        daily_views = (
            PageView.objects.filter(
                project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
            )
            .annotate(date=TruncDate("timestamp"))
            .values("date")
            .annotate(count=Count("id"))
            .order_by("date")
        )
        total_views = PageView.objects.filter(
            project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
        ).count()
        total_events = Event.objects.filter(
            project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
        ).count()

        labels = [entry["date"].strftime("%b %d") for entry in daily_views]
        data = [entry["count"] for entry in daily_views]

        project_trends.append({
            "project": project,
            "total_views": total_views,
            "total_events": total_events,
            "labels": labels,
            "data": data,
            "labels_json": json.dumps(labels),
            "data_json": json.dumps(data),
        })

    context = {
        "projects": projects,
        "project_trends": project_trends,
        "date_start": date_start.isoformat(),
        "date_end": date_end.isoformat(),
        "preset_label": preset_label,
    }
    return render(request, "analytics/trends.html", context)


@login_required
def custom_dashboard(request):
    """Custom widget arrangement page."""
    projects = _get_user_projects(request.user)

    try:
        prefs = request.user.preferences
    except UserPreference.DoesNotExist:
        prefs = UserPreference.objects.create(
            user=request.user,
            visible_widgets=DEFAULT_WIDGETS,
        )

    visible = prefs.visible_widgets or DEFAULT_WIDGETS

    context = {
        "projects": projects,
        "visible_widgets": visible,
        "all_widgets": DEFAULT_WIDGETS,
        "prefs": prefs,
    }
    return render(request, "analytics/custom_dashboard.html", context)


@login_required
@require_POST
def save_widget_layout(request):
    """Save widget order/visibility to UserPreference."""
    try:
        prefs = request.user.preferences
    except UserPreference.DoesNotExist:
        prefs = UserPreference.objects.create(
            user=request.user,
            visible_widgets=DEFAULT_WIDGETS,
        )

    try:
        body = json.loads(request.body)
        widgets = body.get("widgets", DEFAULT_WIDGETS)
    except (json.JSONDecodeError, TypeError):
        widgets = request.POST.getlist("widgets")
        if not widgets:
            widgets = DEFAULT_WIDGETS

    prefs.visible_widgets = widgets
    prefs.save()

    if request.headers.get("HX-Request"):
        return HttpResponse("Layout saved.")
    return JsonResponse({"status": "ok", "widgets": prefs.visible_widgets})


@login_required
def generate_pdf(request, slug):
    """Generate a PDF report for a project."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer,
    )

    projects = _get_user_projects(request.user)
    project = get_object_or_404(projects, slug=slug)
    date_start, date_end, preset_label, prev_start, prev_end = _get_date_range(request)
    start_dt, end_dt = _make_datetimes(date_start, date_end)

    # Gather data
    total_views = PageView.objects.filter(
        project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
    ).count()
    unique_pages = PageView.objects.filter(
        project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
    ).values("url").distinct().count()
    total_events = Event.objects.filter(
        project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
    ).count()
    bounce_rate = _calculate_bounce_rate(project, start_dt, end_dt)
    avg_session = _calculate_avg_session(project, start_dt, end_dt)

    top_pages_data = list(
        PageView.objects.filter(
            project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
        )
        .values("url")
        .annotate(count=Count("id"))
        .order_by("-count")[:15]
    )

    events_data = list(
        Event.objects.filter(
            project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
        )
        .values("name")
        .annotate(count=Count("id"))
        .order_by("-count")[:15]
    )

    country_data = list(
        PageView.objects.filter(
            project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
        )
        .values("country")
        .annotate(count=Count("id"))
        .order_by("-count")[:10]
    )

    device_data = list(
        PageView.objects.filter(
            project=project, timestamp__gte=start_dt, timestamp__lte=end_dt,
        )
        .values("device_type")
        .annotate(count=Count("id"))
        .order_by("-count")
    )

    # Build PDF
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, topMargin=0.75 * inch, bottomMargin=0.75 * inch)
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontSize=20,
        spaceAfter=6,
        textColor=colors.HexColor("#1a1a2e"),
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontSize=10,
        textColor=colors.HexColor("#666666"),
        spaceAfter=20,
    )
    section_style = ParagraphStyle(
        "SectionHeader",
        parent=styles["Heading2"],
        fontSize=14,
        spaceAfter=8,
        spaceBefore=16,
        textColor=colors.HexColor("#16213e"),
    )

    elements = []

    # Title
    elements.append(Paragraph(f"Analytics Report: {project.name}", title_style))
    elements.append(Paragraph(
        f"Period: {date_start.isoformat()} to {date_end.isoformat()} ({preset_label})",
        subtitle_style,
    ))
    elements.append(Spacer(1, 12))

    # Summary stats table
    elements.append(Paragraph("Summary", section_style))
    stats_table_data = [
        ["Metric", "Value"],
        ["Total Pageviews", str(total_views)],
        ["Unique Pages", str(unique_pages)],
        ["Total Events", str(total_events)],
        ["Bounce Rate", f"{bounce_rate}%"],
        ["Avg Session Duration", avg_session],
    ]
    stats_table = Table(stats_table_data, colWidths=[3 * inch, 3 * inch])
    stats_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#16213e")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 11),
        ("ALIGN", (0, 0), (-1, -1), "LEFT"),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 10),
        ("TOPPADDING", (0, 0), (-1, 0), 10),
        ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#f0f0f0")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8f8f8")]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
        ("FONTSIZE", (0, 1), (-1, -1), 10),
        ("TOPPADDING", (0, 1), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 6),
    ]))
    elements.append(stats_table)
    elements.append(Spacer(1, 16))

    # Top Pages
    if top_pages_data:
        elements.append(Paragraph("Top Pages", section_style))
        tp_rows = [["URL", "Views"]]
        for page in top_pages_data:
            url_display = page["url"]
            if len(url_display) > 60:
                url_display = url_display[:57] + "..."
            tp_rows.append([url_display, str(page["count"])])
        tp_table = Table(tp_rows, colWidths=[4.5 * inch, 1.5 * inch])
        tp_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#16213e")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8f8f8")]),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        elements.append(tp_table)
        elements.append(Spacer(1, 16))

    # Events
    if events_data:
        elements.append(Paragraph("Events", section_style))
        ev_rows = [["Event Name", "Count"]]
        for ev in events_data:
            ev_rows.append([ev["name"], str(ev["count"])])
        ev_table = Table(ev_rows, colWidths=[4.5 * inch, 1.5 * inch])
        ev_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#16213e")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8f8f8")]),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        elements.append(ev_table)
        elements.append(Spacer(1, 16))

    # Country breakdown
    if country_data:
        elements.append(Paragraph("Countries", section_style))
        c_rows = [["Country", "Pageviews"]]
        for c in country_data:
            c_rows.append([c["country"] or "Unknown", str(c["count"])])
        c_table = Table(c_rows, colWidths=[4.5 * inch, 1.5 * inch])
        c_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#16213e")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8f8f8")]),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        elements.append(c_table)
        elements.append(Spacer(1, 16))

    # Device breakdown
    if device_data:
        elements.append(Paragraph("Devices", section_style))
        d_rows = [["Device Type", "Pageviews"]]
        for d in device_data:
            d_rows.append([d["device_type"] or "Unknown", str(d["count"])])
        d_table = Table(d_rows, colWidths=[4.5 * inch, 1.5 * inch])
        d_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#16213e")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8f8f8")]),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        elements.append(d_table)

    doc.build(elements)

    log_action(request, "export_pdf", detail=f"PDF report for {project.name}", project=project)

    buffer.seek(0)
    response = HttpResponse(buffer, content_type="application/pdf")
    response["Content-Disposition"] = (
        f'attachment; filename="{project.slug}-report-{date_start}-{date_end}.pdf"'
    )
    return response


@login_required
def pdf_preview(request, slug):
    """HTMX partial with PDF options form."""
    projects = _get_user_projects(request.user)
    project = get_object_or_404(projects, slug=slug)
    date_start, date_end, preset_label, prev_start, prev_end = _get_date_range(request)

    context = {
        "project": project,
        "date_start": date_start.isoformat(),
        "date_end": date_end.isoformat(),
        "preset_label": preset_label,
    }
    return render(request, "analytics/partials/_pdf_options.html", context)
