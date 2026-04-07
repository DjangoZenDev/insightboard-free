from django.urls import path
from . import views

app_name = "analytics"

urlpatterns = [
    # Existing routes
    path("", views.analytics_dashboard, name="dashboard"),
    path("pages/", views.pages_overview, name="pages"),
    path("events/", views.events_overview, name="events"),
    path("reports/", views.reports_overview, name="reports"),
    path("settings/", views.settings_view, name="settings"),
    path("project/<slug:slug>/", views.project_detail, name="project_detail"),
    path("project/<slug:slug>/chart/", views.pageviews_chart, name="pageviews_chart"),
    path("project/<slug:slug>/top-pages/", views.top_pages, name="top_pages"),
    path("project/<slug:slug>/events/", views.events_list, name="events_list"),
    path("project/<slug:slug>/stats/", views.stats_cards, name="stats_cards"),
    path("project/<slug:slug>/export/", views.export_csv, name="export_csv"),
    path("project/<slug:slug>/date-filter/", views.date_filter, name="date_filter"),

    # New chart/data routes
    path("project/<slug:slug>/chart-data/<str:chart_type>/", views.chart_data, name="chart_data"),
    path("project/<slug:slug>/heatmap/", views.heatmap_data, name="heatmap_data"),
    path("project/<slug:slug>/drilldown/<str:metric>/", views.drilldown_metric, name="drilldown_metric"),

    # PDF
    path("project/<slug:slug>/pdf/", views.generate_pdf, name="generate_pdf"),
    path("project/<slug:slug>/pdf-preview/", views.pdf_preview, name="pdf_preview"),

    # Audit log
    path("audit-log/", views.audit_log_view, name="audit_log"),
    path("audit-log/partial/", views.audit_log_partial, name="audit_log_partial"),

    # Saved views
    path("saved-views/", views.saved_views_list, name="saved_views_list"),
    path("saved-views/save/", views.save_view, name="save_view"),
    path("saved-views/<int:pk>/load/", views.load_view, name="load_view"),
    path("saved-views/<int:pk>/delete/", views.delete_view, name="delete_view"),

    # Preferences
    path("preferences/toggle/", views.toggle_preference, name="toggle_preference"),

    # Dashboard variants
    path("trends/", views.trends_dashboard, name="trends"),
    path("custom/", views.custom_dashboard, name="custom_dashboard"),
    path("custom/save-layout/", views.save_widget_layout, name="save_widget_layout"),
]
