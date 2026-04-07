import random
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.utils import timezone

from analytics.models import (
    Project, PageView, Event, AuditLog, UserPreference, SavedView, DEFAULT_WIDGETS,
)


class Command(BaseCommand):
    help = "Seeds the database with sample analytics data for demo purposes."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=30,
            help="Number of days of data to generate (default: 30)",
        )

    def handle(self, *args, **options):
        days = options["days"]
        self.stdout.write("Seeding database with sample data...")

        # Create or get demo user
        user, created = User.objects.get_or_create(
            username="demo",
            defaults={
                "email": "demo@insightboard.dev",
                "is_staff": True,
                "is_superuser": True,
            },
        )
        if created:
            user.set_password("demo1234")
            user.save()
            self.stdout.write(self.style.SUCCESS("Created demo user (demo / demo1234)"))
        else:
            self.stdout.write("Demo user already exists.")

        # Create projects
        projects_data = [
            {"name": "Marketing Site", "slug": "marketing-site"},
            {"name": "SaaS App", "slug": "saas-app"},
            {"name": "Developer Docs", "slug": "developer-docs"},
        ]

        projects = []
        for pd in projects_data:
            project, created = Project.objects.get_or_create(
                slug=pd["slug"],
                defaults={"name": pd["name"], "owner": user},
            )
            projects.append(project)
            status = "Created" if created else "Exists"
            self.stdout.write(f"  {status}: {project.name}")

        # Sample data pools
        urls_by_project = {
            "marketing-site": [
                "https://example.com/",
                "https://example.com/pricing",
                "https://example.com/features",
                "https://example.com/about",
                "https://example.com/blog",
                "https://example.com/blog/analytics-guide",
                "https://example.com/blog/seo-tips",
                "https://example.com/contact",
                "https://example.com/careers",
                "https://example.com/case-studies",
            ],
            "saas-app": [
                "https://app.example.com/dashboard",
                "https://app.example.com/settings",
                "https://app.example.com/reports",
                "https://app.example.com/users",
                "https://app.example.com/billing",
                "https://app.example.com/integrations",
                "https://app.example.com/analytics",
                "https://app.example.com/profile",
            ],
            "developer-docs": [
                "https://docs.example.com/",
                "https://docs.example.com/getting-started",
                "https://docs.example.com/api-reference",
                "https://docs.example.com/authentication",
                "https://docs.example.com/webhooks",
                "https://docs.example.com/sdks/python",
                "https://docs.example.com/sdks/javascript",
                "https://docs.example.com/guides/quickstart",
                "https://docs.example.com/changelog",
            ],
        }

        referrers = [
            "",
            "https://google.com",
            "https://google.com",
            "https://google.com",
            "https://twitter.com",
            "https://github.com",
            "https://reddit.com",
            "https://news.ycombinator.com",
            "https://linkedin.com",
            "https://dev.to",
        ]

        countries = [
            "United States", "United States", "United States",
            "United Kingdom", "United Kingdom",
            "Germany", "France", "Canada", "Australia",
            "Netherlands", "Japan", "India", "Brazil",
            "Sweden", "Spain",
        ]

        devices = ["desktop", "desktop", "desktop", "mobile", "mobile", "tablet"]

        event_names = [
            "signup_started", "signup_completed", "login",
            "page_scroll_50", "page_scroll_100",
            "cta_clicked", "pricing_viewed",
            "trial_started", "feature_used",
            "feedback_submitted", "share_clicked",
            "download_started", "video_played",
        ]

        now = timezone.now()

        # Generate pageviews
        self.stdout.write("Generating pageviews...")
        pageviews = []
        for project in projects:
            project_urls = urls_by_project.get(project.slug, urls_by_project["marketing-site"])
            daily_base = random.randint(40, 120)

            for day_offset in range(days):
                day = now - timedelta(days=day_offset)
                # Add some variance: weekends get less traffic
                weekday = day.weekday()
                multiplier = 0.6 if weekday >= 5 else 1.0
                daily_count = int(daily_base * multiplier * random.uniform(0.7, 1.4))

                for _ in range(daily_count):
                    hour = random.choices(
                        range(24),
                        weights=[
                            1, 1, 1, 1, 1, 2, 3, 5, 8, 10, 11, 10,
                            9, 10, 11, 10, 9, 7, 5, 4, 3, 2, 2, 1,
                        ],
                    )[0]
                    minute = random.randint(0, 59)
                    second = random.randint(0, 59)
                    ts = day.replace(hour=hour, minute=minute, second=second)

                    pageviews.append(
                        PageView(
                            project=project,
                            url=random.choice(project_urls),
                            referrer=random.choice(referrers),
                            country=random.choice(countries),
                            device_type=random.choice(devices),
                            timestamp=ts,
                        )
                    )

        PageView.objects.bulk_create(pageviews, batch_size=1000)
        self.stdout.write(self.style.SUCCESS(f"  Created {len(pageviews)} pageviews"))

        # Generate events
        self.stdout.write("Generating events...")
        events = []
        for project in projects:
            daily_events = random.randint(15, 50)

            for day_offset in range(days):
                day = now - timedelta(days=day_offset)
                count = int(daily_events * random.uniform(0.5, 1.5))

                for _ in range(count):
                    hour = random.randint(0, 23)
                    minute = random.randint(0, 59)
                    ts = day.replace(hour=hour, minute=minute, second=random.randint(0, 59))

                    event_name = random.choice(event_names)
                    props = {}
                    if event_name == "cta_clicked":
                        props = {"button": random.choice(["hero", "navbar", "footer", "sidebar"])}
                    elif event_name == "feature_used":
                        props = {"feature": random.choice(["export", "filter", "search", "chart"])}
                    elif event_name == "signup_completed":
                        props = {"plan": random.choice(["free", "pro", "enterprise"])}

                    events.append(
                        Event(
                            project=project,
                            name=event_name,
                            properties=props,
                            timestamp=ts,
                        )
                    )

        Event.objects.bulk_create(events, batch_size=1000)
        self.stdout.write(self.style.SUCCESS(f"  Created {len(events)} events"))

        # Create user preferences
        UserPreference.objects.update_or_create(
            user=user,
            defaults={
                "default_date_range": "30d",
                "compact_mode": False,
                "visible_widgets": DEFAULT_WIDGETS,
                "theme": "light",
            },
        )
        self.stdout.write(self.style.SUCCESS("  Created user preferences"))

        # Create saved views
        SavedView.objects.filter(user=user).delete()
        saved_views_data = [
            {
                "name": "Marketing Last 7 Days",
                "project": projects[0],
                "date_range_preset": "7d",
                "layout": "overview",
            },
            {
                "name": "SaaS App Monthly",
                "project": projects[1],
                "date_range_preset": "30d",
                "layout": "overview",
            },
            {
                "name": "All Projects Quarterly",
                "project": None,
                "date_range_preset": "90d",
                "layout": "trends",
            },
        ]
        for sv in saved_views_data:
            SavedView.objects.create(user=user, **sv)
        self.stdout.write(self.style.SUCCESS(f"  Created {len(saved_views_data)} saved views"))

        # Create audit log entries
        AuditLog.objects.filter(user=user).delete()
        now = timezone.now()
        audit_actions = [
            ("view_dashboard", "Viewed main dashboard", None),
            ("view_project", "Viewed Marketing Site analytics", projects[0]),
            ("view_project", "Viewed SaaS App analytics", projects[1]),
            ("export_csv", "Exported pageviews CSV for Marketing Site", projects[0]),
            ("view_project", "Viewed Developer Docs analytics", projects[2]),
            ("change_settings", "Updated profile settings", None),
            ("view_dashboard", "Viewed main dashboard", None),
            ("export_csv", "Exported events CSV for SaaS App", projects[1]),
            ("save_view", "Saved view: Marketing Last 7 Days", projects[0]),
            ("view_project", "Viewed Marketing Site analytics", projects[0]),
            ("view_dashboard", "Viewed trends dashboard", None),
            ("export_csv", "Exported pageviews CSV for Developer Docs", projects[2]),
            ("change_settings", "Changed default date range to 30 days", None),
            ("view_project", "Viewed SaaS App analytics", projects[1]),
            ("save_view", "Saved view: All Projects Quarterly", None),
            ("view_dashboard", "Viewed main dashboard", None),
            ("drilldown", "Viewed country breakdown for Marketing Site", projects[0]),
            ("view_project", "Viewed Developer Docs analytics", projects[2]),
            ("export_csv", "Exported events CSV for Developer Docs", projects[2]),
            ("view_dashboard", "Viewed custom dashboard", None),
            ("change_settings", "Toggled compact mode", None),
            ("view_project", "Viewed Marketing Site analytics", projects[0]),
            ("drilldown", "Viewed device breakdown for SaaS App", projects[1]),
            ("view_dashboard", "Viewed main dashboard", None),
            ("export_csv", "Exported pageviews CSV for SaaS App", projects[1]),
        ]

        for i, (action, detail, project) in enumerate(audit_actions):
            AuditLog.objects.create(
                user=user,
                action=action,
                detail=detail,
                project=project,
                ip_address="127.0.0.1",
                timestamp=now - timedelta(hours=i * 3, minutes=random.randint(0, 59)),
            )
        self.stdout.write(self.style.SUCCESS(f"  Created {len(audit_actions)} audit log entries"))

        self.stdout.write(self.style.SUCCESS("\nSeeding complete!"))
        self.stdout.write(f"  Login: demo / demo1234")
        self.stdout.write(f"  Projects: {', '.join(p.name for p in projects)}")
