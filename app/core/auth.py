"""Sign-in, roles and tenancy.

Owners run the workspace: settings, plan, team, deleting. Staff do the day's
work: clients, invoices, payments. Both only ever see their own workspace.
"""

from datetime import datetime
from functools import wraps

from flask import current_app, flash, g, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

OWNER = "owner"
STAFF = "staff"
ROLES = (OWNER, STAFF)

PERMISSIONS = {
    OWNER: {"read", "write", "delete", "settings", "billing", "team", "export", "activity"},
    STAFF: {"read", "write", "export"},
}


class AuthError(ValueError):
    """Raised when an account or a workspace cannot be created."""


def slugify(name):
    slug = "".join(char if char.isalnum() else "-" for char in (name or "").strip().lower())
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug.strip("-") or "workspace"


def create_tenant(db, name, plan="free"):
    name = (name or "").strip()
    if not name:
        raise AuthError("A workspace needs a name.")
    base = slugify(name)
    slug, index = base, 1
    while db.execute("SELECT 1 FROM tenants WHERE slug = ?", (slug,)).fetchone():
        index += 1
        slug = "%s-%d" % (base, index)
    cur = db.execute(
        "INSERT INTO tenants (name, slug, plan, created_at) VALUES (?, ?, ?, ?)",
        (name, slug, plan, datetime.now().isoformat(timespec="minutes")),
    )
    db.commit()
    return cur.lastrowid


def create_user(db, tenant_id, username, password, role=OWNER, lang="ar"):
    username = (username or "").strip()
    if not username:
        raise AuthError("A user needs a username.")
    if not password or len(password) < 8:
        raise AuthError("A password needs at least eight characters.")
    if role not in ROLES:
        raise AuthError("Pick owner or staff.")
    if find_user(db, username) is not None:
        raise AuthError("%s is already a user." % username)
    cur = db.execute(
        "INSERT INTO users (tenant_id, username, password_hash, role, lang, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (
            tenant_id,
            username,
            generate_password_hash(password),
            role,
            lang if lang in ("en", "ar") else "ar",
            datetime.now().isoformat(timespec="minutes"),
        ),
    )
    db.commit()
    return cur.lastrowid


def sign_up(db, workspace_name, username, password, lang="ar"):
    """A new business: its workspace, its owner, and the default settings."""
    tenant_id = create_tenant(db, workspace_name)
    try:
        user_id = create_user(db, tenant_id, username, password, OWNER, lang)
    except AuthError:
        db.execute("DELETE FROM tenants WHERE id = ?", (tenant_id,))
        db.commit()
        raise
    from app.core import settings

    settings.save(db, tenant_id, {"business_name": workspace_name})
    return tenant_id, user_id


def find_user(db, username):
    return db.execute(
        "SELECT * FROM users WHERE username = ? COLLATE NOCASE", ((username or "").strip(),)
    ).fetchone()


def check_login(db, username, password):
    row = find_user(db, username)
    if row is None or not password:
        return None
    if not check_password_hash(row["password_hash"], password):
        return None
    return row


def can(role, action):
    return action in PERMISSIONS.get(role, set())


def current_user():
    if "user" not in g:
        import sqlite3

        user_id = session.get("user_id")
        if user_id is None:
            g.user = None
        else:
            db = sqlite3.connect(current_app.config["DATABASE"])
            db.row_factory = sqlite3.Row
            try:
                g.user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            finally:
                db.close()
    return g.user


def tenant_id():
    user = current_user()
    return user["tenant_id"] if user else None


def sign_in(user):
    session.clear()
    session["user_id"] = user["id"]
    session["lang"] = user["lang"] if user["lang"] in ("en", "ar") else "ar"


def sign_out():
    session.clear()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def needs(action):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            user = current_user()
            if not can(user["role"], action):
                flash("error.forbidden", "error")
                return redirect(url_for("dashboard"))
            return view(*args, **kwargs)

        return wrapped

    return decorator
