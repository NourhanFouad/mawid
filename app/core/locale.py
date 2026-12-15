"""Country, currency, VAT rate and calendars, kept per workspace.

The product is not Egypt-only: a workspace picks its country once and the
currency, the VAT rate and the date calendar follow from it. The rate is a
setting, not a constant, so a workspace can override the country default.
"""

from datetime import date, datetime

COUNTRIES = {
    "EG": {"name_en": "Egypt", "name_ar": "مصر", "currency": "EGP", "vat": "14"},
    "SA": {"name_en": "Saudi Arabia", "name_ar": "السعودية", "currency": "SAR", "vat": "15"},
    "AE": {"name_en": "United Arab Emirates", "name_ar": "الإمارات", "currency": "AED", "vat": "5"},
    "KW": {"name_en": "Kuwait", "name_ar": "الكويت", "currency": "KWD", "vat": "0"},
    "QA": {"name_en": "Qatar", "name_ar": "قطر", "currency": "QAR", "vat": "0"},
    "JO": {"name_en": "Jordan", "name_ar": "الأردن", "currency": "JOD", "vat": "16"},
    "MA": {"name_en": "Morocco", "name_ar": "المغرب", "currency": "MAD", "vat": "20"},
    "GB": {"name_en": "United Kingdom", "name_ar": "المملكة المتحدة", "currency": "GBP", "vat": "20"},
    "US": {"name_en": "United States", "name_ar": "الولايات المتحدة", "currency": "USD", "vat": "0"},
}

CURRENCIES = ("EGP", "SAR", "AED", "KWD", "QAR", "JOD", "MAD", "GBP", "USD", "EUR")

CALENDARS = ("gregorian", "hijri", "both")

HIJRI_MONTHS_AR = (
    "محرم", "صفر", "ربيع الأول", "ربيع الآخر", "جمادى الأولى", "جمادى الآخرة",
    "رجب", "شعبان", "رمضان", "شوال", "ذو القعدة", "ذو الحجة",
)
HIJRI_MONTHS_EN = (
    "Muharram", "Safar", "Rabi I", "Rabi II", "Jumada I", "Jumada II",
    "Rajab", "Sha'ban", "Ramadan", "Shawwal", "Dhu al-Qi'dah", "Dhu al-Hijjah",
)


def country_name(code, lang="en"):
    entry = COUNTRIES.get((code or "").upper())
    if entry is None:
        return code or ""
    return entry["name_ar"] if lang == "ar" else entry["name_en"]


def country_defaults(code):
    """Currency and VAT rate that come with a country."""
    entry = COUNTRIES.get((code or "").upper())
    if entry is None:
        raise ValueError("Unknown country %s." % code)
    return {"currency": entry["currency"], "tax_rate": entry["vat"]}


def money(cents, currency="EGP"):
    return "%s %s" % (currency, format(int(cents or 0) / 100, ",.2f"))


def _julian_day(day):
    year, month, date_of_month = day.year, day.month, day.day
    shift = (14 - month) // 12
    y = year + 4800 - shift
    m = month + 12 * shift - 3
    return (
        date_of_month
        + (153 * m + 2) // 5
        + 365 * y
        + y // 4
        - y // 100
        + y // 400
        - 32045
    )


def hijri_parts(day):
    """Tabular (Kuwaiti algorithm) Hijri date: year, month, day.

    This is arithmetic, not a moon sighting, so it can be a day out from the
    calendar a mosque or a government prints. The screen says so.
    """
    if isinstance(day, datetime):
        day = day.date()
    if isinstance(day, str):
        day = datetime.strptime(day[:10], "%Y-%m-%d").date()
    julian = _julian_day(day)
    length = julian - 1948440 + 10632
    cycles = (length - 1) // 10631
    length = length - 10631 * cycles + 354
    year_shift = ((10985 - length) // 5316) * ((50 * length) // 17719) + (length // 5670) * (
        (43 * length) // 15238
    )
    length = (
        length
        - ((30 - year_shift) // 15) * ((17719 * year_shift) // 50)
        - (year_shift // 16) * ((15238 * year_shift) // 43)
        + 29
    )
    month = (24 * length) // 709
    date_of_month = length - (709 * month) // 24
    year = 30 * cycles + year_shift - 30
    return year, month, date_of_month


def hijri_label(day, lang="en"):
    year, month, date_of_month = hijri_parts(day)
    if lang == "ar":
        return "%d %s %d هـ" % (date_of_month, HIJRI_MONTHS_AR[month - 1], year)
    return "%d %s %d AH" % (date_of_month, HIJRI_MONTHS_EN[month - 1], year)


def gregorian_label(day, lang="en"):
    if isinstance(day, datetime):
        day = day.date()
    if isinstance(day, str):
        day = datetime.strptime(day[:10], "%Y-%m-%d").date()
    return day.isoformat()


def date_label(day, calendar="gregorian", lang="en"):
    """One date, in the calendar the workspace chose."""
    gregorian = gregorian_label(day, lang)
    if calendar == "hijri":
        return hijri_label(day, lang)
    if calendar == "both":
        return "%s · %s" % (gregorian, hijri_label(day, lang))
    return gregorian


def month_label(day, lang="en"):
    if isinstance(day, str):
        day = datetime.strptime(day[:10], "%Y-%m-%d").date()
    return day.strftime("%Y-%m") if lang == "en" else day.strftime("%Y-%m")
