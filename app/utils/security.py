from functools import wraps
from flask import jsonify, redirect, request, url_for
from flask_login import current_user


def admin_required(fn):
    """Protect routes that require an active ADMIN user."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        wants_json = request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json"
        if not current_user.is_authenticated:
            if wants_json:
                return jsonify({"error": "Authentication required."}), 401
            return redirect(url_for("pages.login_page"))
        if not current_user.enabled:
            if wants_json:
                return jsonify({"error": "Account is disabled."}), 403
            return redirect(url_for("pages.login_page"))
        if (current_user.role or "").upper() != "ADMIN":
            if wants_json:
                return jsonify({"error": "Administrator privileges required."}), 403
            return redirect(url_for("pages.dashboard_page"))
        return fn(*args, **kwargs)

    return wrapper


def active_login_required(fn):
    """Require an authenticated and enabled user for API or page routes."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        wants_json = request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json"
        if not current_user.is_authenticated:
            if wants_json:
                return jsonify({"error": "Sign in required."}), 401
            return redirect(url_for("pages.login_page"))
        if not current_user.enabled:
            if wants_json:
                return jsonify({"error": "Your account has been disabled."}), 403
            return redirect(url_for("pages.login_page"))
        return fn(*args, **kwargs)

    return wrapper
