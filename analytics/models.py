from django.db import models
from django.conf import settings
from django.utils.text import slugify


class Project(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="projects",
    )
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)


class PageView(models.Model):
    DEVICE_CHOICES = [
        ("desktop", "Desktop"),
        ("mobile", "Mobile"),
        ("tablet", "Tablet"),
    ]

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="pageviews"
    )
    url = models.URLField(max_length=2000)
    referrer = models.URLField(max_length=2000, blank=True, default="")
    country = models.CharField(max_length=100, blank=True, default="")
    device_type = models.CharField(
        max_length=10, choices=DEVICE_CHOICES, default="desktop"
    )
    timestamp = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self):
        return f"{self.url} - {self.timestamp}"


class Event(models.Model):
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="events"
    )
    name = models.CharField(max_length=200, db_index=True)
    properties = models.JSONField(default=dict, blank=True)
    timestamp = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self):
        return f"{self.name} - {self.timestamp}"


class Report(models.Model):
    CHART_TYPE_CHOICES = [
        ("line", "Line Chart"),
        ("bar", "Bar Chart"),
        ("pie", "Pie Chart"),
        ("area", "Area Chart"),
        ("donut", "Donut Chart"),
        ("funnel", "Funnel Chart"),
        ("table", "Table"),
    ]

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="reports"
    )
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True, default="")
    chart_type = models.CharField(
        max_length=10, choices=CHART_TYPE_CHOICES, default="line"
    )
    date_range_start = models.DateField()
    date_range_end = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class AuditLog(models.Model):
    ACTION_CHOICES = [
        ("view_dashboard", "Viewed Dashboard"),
        ("view_project", "Viewed Project"),
        ("view_report", "Viewed Report"),
        ("export_csv", "Exported CSV"),
        ("export_pdf", "Exported PDF"),
        ("change_settings", "Changed Settings"),
        ("save_view", "Saved View"),
        ("create_report", "Created Report"),
        ("drilldown", "Viewed Drilldown"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="audit_logs"
    )
    action = models.CharField(max_length=50, choices=ACTION_CHOICES)
    detail = models.TextField(blank=True, default="")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    project = models.ForeignKey(
        Project, on_delete=models.SET_NULL, null=True, blank=True
    )
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-timestamp"]
        verbose_name = "Audit Log"
        verbose_name_plural = "Audit Logs"

    def __str__(self):
        return f"{self.user.username}: {self.get_action_display()} @ {self.timestamp}"


class UserPreference(models.Model):
    DATE_RANGE_CHOICES = [
        ("today", "Today"),
        ("7d", "Last 7 Days"),
        ("30d", "Last 30 Days"),
        ("90d", "Last 90 Days"),
    ]

    THEME_CHOICES = [
        ("light", "Light"),
        ("dark", "Dark"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="preferences"
    )
    default_date_range = models.CharField(
        max_length=10, choices=DATE_RANGE_CHOICES, default="30d"
    )
    favorite_project = models.ForeignKey(
        Project, on_delete=models.SET_NULL, null=True, blank=True
    )
    compact_mode = models.BooleanField(default=False)
    visible_widgets = models.JSONField(
        default=list, blank=True,
        help_text="List of visible widget IDs: stats, chart, top_pages, events, countries, devices"
    )
    theme = models.CharField(max_length=10, choices=THEME_CHOICES, default="light")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "User Preference"
        verbose_name_plural = "User Preferences"

    def __str__(self):
        return f"Preferences for {self.user.username}"


class SavedView(models.Model):
    LAYOUT_CHOICES = [
        ("overview", "Overview"),
        ("reports", "Reports"),
        ("trends", "Trends"),
        ("custom", "Custom"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_views"
    )
    name = models.CharField(max_length=200)
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, null=True, blank=True
    )
    date_range_preset = models.CharField(max_length=10, blank=True, default="")
    date_start = models.DateField(null=True, blank=True)
    date_end = models.DateField(null=True, blank=True)
    filters = models.JSONField(default=dict, blank=True)
    layout = models.CharField(max_length=20, choices=LAYOUT_CHOICES, default="overview")
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.user.username})"


# Default visible widgets for new users
DEFAULT_WIDGETS = ["stats", "chart", "top_pages", "events", "countries", "devices"]
