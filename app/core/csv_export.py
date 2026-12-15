"""Lists out of the system as CSV that Excel opens with Arabic intact.

The byte-order mark is what makes Excel read Arabic in UTF-8 instead of
mojibake, so every export starts with it.
"""

import csv
import io

BOM = "\ufeff"


def to_csv(headers, rows):
    """A CSV document as bytes, ready to send as a download."""
    buffer = io.StringIO()
    buffer.write(BOM)
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(headers)
    for row in rows:
        writer.writerow(["" if value is None else value for value in row])
    return buffer.getvalue().encode("utf-8")


def filename(stem, day=None):
    day = day or __import__("datetime").date.today()
    stamp = day.isoformat() if hasattr(day, "isoformat") else str(day)
    safe = "".join(char if char.isalnum() or char in "-_" else "-" for char in stem)
    return "%s-%s.csv" % (safe.strip("-") or "export", stamp)
