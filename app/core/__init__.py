"""Shared core used by every system in this set.

One copy of the parts that are the same in all of them: sign-in and roles,
business settings, English and Arabic, the activity log, CSV export, backup
and restore, and pagination. Each app imports it and adds its own screens.
"""

from app.core import activity, auth, backup, csv_export, i18n, pagination, schema, settings

__all__ = ["activity", "auth", "backup", "csv_export", "i18n", "pagination", "schema", "settings"]
