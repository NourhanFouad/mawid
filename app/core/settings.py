"""Business settings, kept per workspace."""

DEFAULTS = {
    "business_name": "",
    "phone": "",
    "address": "",
    "email": "",
    "country": "EG",
    "currency": "EGP",
    "tax_rate": "14",
    "vat_number": "",
    "invoice_prefix": "INV",
    "calendar": "gregorian",
    "is_demo": "0",
}


class SettingsError(ValueError):
    """Raised when a setting cannot be saved."""


def get_all(db, tenant_id):
    rows = db.execute("SELECT key, value FROM settings WHERE tenant_id = ?", (tenant_id,)).fetchall()
    values = dict(DEFAULTS)
    for row in rows:
        values[row["key"]] = row["value"]
    return values


def get(db, tenant_id, key, default=None):
    row = db.execute(
        "SELECT value FROM settings WHERE tenant_id = ? AND key = ?", (tenant_id, key)
    ).fetchone()
    if row is not None:
        return row["value"]
    return DEFAULTS.get(key, default)


def save(db, tenant_id, values):
    clean = {}
    for key, value in values.items():
        if key not in DEFAULTS:
            raise SettingsError("Unknown setting %s." % key)
        clean[key] = ("" if value is None else str(value)).strip()
    current = get_all(db, tenant_id)
    if not clean.get("business_name", current["business_name"]):
        raise SettingsError("The business needs a name.")
    try:
        rate = float(clean.get("tax_rate", current["tax_rate"]) or 0)
    except ValueError:
        raise SettingsError("The tax rate must be a number.")
    if rate < 0 or rate > 100:
        raise SettingsError("The tax rate must be between 0 and 100.")
    if "country" in clean:
        from app.core import locale

        if clean["country"] not in locale.COUNTRIES:
            raise SettingsError("Pick a country from the list.")
    if "currency" in clean:
        from app.core import locale

        if clean["currency"] not in locale.CURRENCIES:
            raise SettingsError("Pick a currency from the list.")
    if "calendar" in clean:
        from app.core import locale

        if clean["calendar"] not in locale.CALENDARS:
            raise SettingsError("Pick a calendar from the list.")
    for key, value in clean.items():
        db.execute(
            "INSERT INTO settings (tenant_id, key, value) VALUES (?, ?, ?)"
            " ON CONFLICT(tenant_id, key) DO UPDATE SET value = excluded.value",
            (tenant_id, key, value),
        )
    db.commit()
    return get_all(db, tenant_id)
