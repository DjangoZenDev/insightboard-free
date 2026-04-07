from .models import UserPreference, SavedView, DEFAULT_WIDGETS


def user_preferences(request):
    """Context processor that provides user preferences to all templates."""
    if not hasattr(request, "user") or not request.user.is_authenticated:
        return {
            "user_prefs": None,
            "theme": "light",
            "compact_mode": False,
            "default_date_range": "30d",
            "saved_views_count": 0,
        }

    try:
        prefs = request.user.preferences
    except UserPreference.DoesNotExist:
        prefs = UserPreference.objects.create(
            user=request.user,
            visible_widgets=DEFAULT_WIDGETS,
        )

    saved_views_count = SavedView.objects.filter(user=request.user).count()

    return {
        "user_prefs": prefs,
        "theme": prefs.theme,
        "compact_mode": prefs.compact_mode,
        "default_date_range": prefs.default_date_range,
        "saved_views_count": saved_views_count,
    }
