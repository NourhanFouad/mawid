"""Who changed what inside a workspace, and when."""

from datetime import date, datetime


def log(db, tenant_id, username, action, entity="", detail="", at=None):
    """Record one change. `at` lets the demo seed write entries on past days."""
    when = at or datetime.now()
    if isinstance(when, datetime):
        when = when.isoformat(timespec="minutes")
    elif isinstance(when, date):
        when = when.isoformat() + "T09:00"
    db.execute(
        "INSERT INTO activity (tenant_id, at, username, action, entity, detail) VALUES (?, ?, ?, ?, ?, ?)",
        (
            tenant_id,
            when,
            username or "system",
            action,
            entity or "",
            detail or "",
        ),
    )
    db.commit()


def recent(db, tenant_id, limit=50):
    return db.execute(
        "SELECT * FROM activity WHERE tenant_id = ? ORDER BY at DESC, id DESC LIMIT ?",
        (tenant_id, limit),
    ).fetchall()
