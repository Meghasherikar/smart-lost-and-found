import os
from flask import Blueprint, current_app, redirect, render_template, send_from_directory, url_for
from flask_login import current_user, logout_user
from app.models import Claim, DuplicateFlag, Item, Notification
from app.services.matching_service import find_matches_for_item
from app.services.qr_service import resolve_qr_identifier
from app.utils.constants import CATEGORIES, ITEM_STATUSES
from app.utils.security import active_login_required, admin_required

pages_bp = Blueprint("pages", __name__)


@pages_bp.get("/")
@pages_bp.get("/dashboard")
def dashboard_page():
    total_items = Item.query.count()
    lost_count = Item.query.filter_by(report_type="LOST").count()
    found_count = Item.query.filter_by(report_type="FOUND").count()
    returned_count = Item.query.filter(Item.status.in_(["RETURNED", "CLAIMED"])).count()

    # Calculate real potential matches count across active LOST items
    potential_matches_count = 0
    active_lost = Item.query.filter(
        Item.report_type == "LOST", Item.status.in_(["OPEN", "MATCHED"])
    ).all()
    for lost in active_lost:
        matches = find_matches_for_item(lost)
        potential_matches_count += sum(1 for m in matches if m["score"] >= 45)

    recent_reports = Item.query.order_by(Item.created_at.desc()).limit(6).all()
    recent_notifications = []
    if current_user.is_authenticated:
        recent_notifications = (
            Notification.query.filter_by(user_id=current_user.id)
            .order_by(Notification.created_at.desc())
            .limit(5)
            .all()
        )

    return render_template(
        "dashboard.html",
        active_page="dashboard",
        kpis={
            "total": total_items,
            "lost": lost_count,
            "found": found_count,
            "matches": potential_matches_count,
            "returned": returned_count,
        },
        recent_reports=recent_reports,
        recent_notifications=recent_notifications,
    )


@pages_bp.get("/browse")
def browse_page():
    return render_template(
        "browse.html",
        active_page="browse",
        categories=CATEGORIES,
        statuses=ITEM_STATUSES,
    )


@pages_bp.get("/report/lost")
@active_login_required
def report_lost_page():
    return render_template(
        "report_form.html",
        active_page="report_lost",
        report_type="LOST",
        categories=CATEGORIES,
    )


@pages_bp.get("/report/found")
@active_login_required
def report_found_page():
    return render_template(
        "report_form.html",
        active_page="report_found",
        report_type="FOUND",
        categories=CATEGORIES,
    )


@pages_bp.get("/matches")
def matches_page():
    return render_template("matches.html", active_page="matches")


@pages_bp.get("/map")
def map_page():
    return render_template("map.html", active_page="map")


@pages_bp.get("/my-reports")
@active_login_required
def my_reports_page():
    my_items = Item.query.filter_by(user_id=current_user.id).order_by(Item.created_at.desc()).all()
    my_claims = Claim.query.filter_by(claimant_id=current_user.id).order_by(Claim.created_at.desc()).all()
    incoming_claims = (
        Claim.query.join(Item, Claim.item_id == Item.id)
        .filter(Item.user_id == current_user.id)
        .order_by(Claim.created_at.desc())
        .all()
    )
    return render_template(
        "my_reports.html",
        active_page="my_reports",
        my_items=my_items,
        my_claims=my_claims,
        incoming_claims=incoming_claims,
    )


@pages_bp.get("/notifications")
@active_login_required
def notifications_page():
    notifs = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .all()
    )
    return render_template("notifications.html", active_page="notifications", notifications=notifs)


@pages_bp.get("/profile")
@active_login_required
def profile_page():
    items_count = Item.query.filter_by(user_id=current_user.id).count()
    claims_count = Claim.query.filter_by(claimant_id=current_user.id).count()
    return render_template(
        "profile.html",
        active_page="profile",
        items_count=items_count,
        claims_count=claims_count,
    )


@pages_bp.get("/items/<int:item_id>")
def item_detail_page(item_id: int):
    item = Item.query.get(item_id)
    if not item:
        return render_template("item_not_found.html", active_page="browse", code=str(item_id)), 404
    is_owner_or_admin = current_user.is_authenticated and (
        current_user.is_admin or item.user_id == current_user.id
    )
    return render_template(
        "item_detail.html",
        active_page="browse",
        item=item,
        is_owner_or_admin=is_owner_or_admin,
    )


@pages_bp.get("/items/qr/<qr_code>")
def item_qr_landing(qr_code: str):
    item = resolve_qr_identifier(qr_code)
    if not item:
        return render_template("item_not_found.html", active_page="browse", code=qr_code), 404
    return redirect(url_for("pages.item_detail_page", item_id=item.id))


@pages_bp.get("/admin")
@admin_required
def admin_page():
    return render_template("admin.html", active_page="admin")


@pages_bp.get("/login")
def login_page():
    if current_user.is_authenticated and current_user.enabled:
        return redirect(url_for("pages.dashboard_page"))
    return render_template("login.html")


@pages_bp.get("/register")
def register_page():
    if current_user.is_authenticated and current_user.enabled:
        return redirect(url_for("pages.dashboard_page"))
    return render_template("register.html")


@pages_bp.post("/logout")
def logout_form():
    logout_user()
    return redirect(url_for("pages.login_page"))


@pages_bp.get("/uploads/<path:filename>")
def serve_upload(filename: str):
    upload_dir = current_app.config["UPLOAD_FOLDER"]
    return send_from_directory(upload_dir, filename)
