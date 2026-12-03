from collections import defaultdict
from datetime import datetime
from flask import Blueprint, jsonify, request
from flask_login import current_user
from sqlalchemy import func
from app.extensions import db
from app.models import (
    ActivityLog,
    Claim,
    DuplicateFlag,
    Item,
    Notification,
    User,
)
from app.services.status_service import create_notification, log_activity
from app.utils.security import admin_required

admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")


@admin_bp.get("/analytics")
@admin_required
def analytics():
    total_users = User.query.count()
    total_items = Item.query.count()
    open_lost = Item.query.filter_by(report_type="LOST", status="OPEN").count()
    open_found = Item.query.filter_by(report_type="FOUND", status="OPEN").count()
    resolved_items = Item.query.filter(Item.status.in_(["CLAIMED", "RETURNED", "CLOSED"])).count()
    returned_items = Item.query.filter_by(status="RETURNED").count()
    recovery_rate = round((resolved_items / total_items) * 100, 1) if total_items else 0.0
    pending_claims = Claim.query.filter_by(status="PENDING").count()
    flagged_duplicates = DuplicateFlag.query.filter_by(status="PENDING_REVIEW").count()

    # Category distribution
    cat_rows = db.session.query(Item.category, func.count(Item.id)).group_by(Item.category).all()
    category_distribution = {cat: count for cat, count in cat_rows if cat}

    # Status distribution
    status_rows = db.session.query(Item.status, func.count(Item.id)).group_by(Item.status).all()
    status_distribution = {st: count for st, count in status_rows if st}

    # Lost vs Found distribution
    lost_count = Item.query.filter_by(report_type="LOST").count()
    found_count = Item.query.filter_by(report_type="FOUND").count()

    # Monthly reports (works identically across MySQL and SQLite)
    monthly = defaultdict(lambda: {"lost": 0, "found": 0, "resolved": 0})
    for it in Item.query.order_by(Item.date_reported.asc()).all():
        dt = it.date_reported or it.created_at
        key = dt.strftime("%Y-%m") if dt else "Unknown"
        if it.report_type == "LOST":
            monthly[key]["lost"] += 1
        else:
            monthly[key]["found"] += 1
        if it.status in ("CLAIMED", "RETURNED", "CLOSED"):
            monthly[key]["resolved"] += 1

    monthly_labels = sorted(monthly.keys())[-6:]
    monthly_reports = [
        {
            "month": m,
            "lost": monthly[m]["lost"],
            "found": monthly[m]["found"],
            "resolved": monthly[m]["resolved"],
        }
        for m in monthly_labels
    ]

    return jsonify(
        {
            "totalUsers": total_users,
            "totalItems": total_items,
            "openLost": open_lost,
            "openFound": open_found,
            "resolvedItems": resolved_items,
            "returnedItems": returned_items,
            "recoveryRate": recovery_rate,
            "pendingClaims": pending_claims,
            "flaggedDuplicates": flagged_duplicates,
            "categoryDistribution": category_distribution,
            "statusDistribution": status_distribution,
            "typeDistribution": {"LOST": lost_count, "FOUND": found_count},
            "monthlyReports": monthly_reports,
        }
    )


@admin_bp.get("/claims/pending")
@admin_required
def pending_claims():
    claims = Claim.query.filter_by(status="PENDING").order_by(Claim.created_at.desc()).all()
    return jsonify([c.to_dict(include_contact=True) for c in claims])


@admin_bp.get("/claims")
@admin_required
def all_claims():
    claims = Claim.query.order_by(Claim.created_at.desc()).all()
    return jsonify([c.to_dict(include_contact=True) for c in claims])


@admin_bp.get("/duplicates")
@admin_required
def list_duplicates():
    flags = DuplicateFlag.query.order_by(DuplicateFlag.created_at.desc()).all()
    return jsonify([f.to_dict() for f in flags])


@admin_bp.post("/duplicates/<int:flag_id>/resolve")
@admin_required
def resolve_duplicate(flag_id: int):
    flag = DuplicateFlag.query.get(flag_id)
    if not flag:
        return jsonify({"error": "Duplicate flag not found."}), 404

    data = request.get_json(silent=True) or {}
    decision = (data.get("status") or "").strip().upper()
    if decision not in ("CONFIRMED_DUPLICATE", "DISMISSED"):
        return jsonify({"error": "Status must be CONFIRMED_DUPLICATE or DISMISSED."}), 400

    flag.status = decision
    flag.reviewed_by_id = current_user.id
    flag.reviewed_at = datetime.utcnow()

    if flag.item:
        if decision == "DISMISSED":
            flag.item.is_duplicate = False
            flag.item.duplicate_of_id = None
        else:
            flag.item.is_duplicate = True

    log_activity(
        "DUPLICATE_REVIEWED",
        f"Duplicate flag #{flag.id} for item #{flag.item_id} marked {decision}",
        user=current_user,
        item_id=flag.item_id,
    )
    db.session.commit()
    return jsonify(flag.to_dict())


@admin_bp.get("/items")
@admin_required
def list_all_items():
    items = Item.query.order_by(Item.created_at.desc()).all()
    return jsonify([it.to_dict(include_private=True) for it in items])


@admin_bp.get("/users")
@admin_required
def list_users():
    users = User.query.order_by(User.created_at.desc()).all()
    output = []
    for u in users:
        d = u.to_dict(include_private=True)
        d["itemCount"] = u.items.count()
        d["claimCount"] = u.claims.count()
        output.append(d)
    return jsonify(output)


@admin_bp.post("/users/<int:user_id>/toggle-status")
@admin_required
def toggle_user_status(user_id: int):
    user = User.query.get(user_id)
    if not user:
        return jsonify({"error": "User not found."}), 404
    if user.id == current_user.id:
        return jsonify({"error": "You cannot disable your own administrator account."}), 400

    user.enabled = not user.enabled
    state_label = "ENABLED" if user.enabled else "DISABLED"
    log_activity(
        "USER_ACCESS_CHANGED",
        f"Administrator {current_user.name} {state_label} account {user.email}",
        user=current_user,
    )
    db.session.commit()
    return jsonify({"message": f"User {user.email} is now {state_label.lower()}.", "enabled": user.enabled})


@admin_bp.get("/activity")
@admin_required
def list_activity():
    logs = ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(100).all()
    return jsonify([l.to_dict() for l in logs])


@admin_bp.get("/notifications")
@admin_required
def list_system_notifications():
    notifs = Notification.query.order_by(Notification.created_at.desc()).limit(100).all()
    output = []
    for n in notifs:
        d = n.to_dict()
        d["recipientName"] = n.user.name if n.user else "Unknown"
        d["recipientEmail"] = n.user.email if n.user else ""
        output.append(d)
    return jsonify(output)


@admin_bp.post("/notifications/send")
@admin_required
def send_admin_notification():
    data = request.get_json(silent=True) or {}
    target_user_id = data.get("userId")
    title = (data.get("title") or "").strip()
    message = (data.get("message") or "").strip()

    if not title or not message:
        return jsonify({"error": "Title and message are required."}), 400

    if target_user_id:
        user = User.query.get(int(target_user_id))
        if not user:
            return jsonify({"error": "Target user not found."}), 404
        create_notification(user.id, title, message, event_type="ADMIN_NOTICE")
        count = 1
    else:
        users = User.query.filter_by(enabled=True).all()
        for u in users:
            create_notification(u.id, title, message, event_type="ADMIN_NOTICE")
        count = len(users)

    log_activity(
        "ADMIN_NOTIFICATION_SENT",
        f"Sent notification '{title}' to {count} user(s)",
        user=current_user,
    )
    db.session.commit()
    return jsonify({"message": f"Notification sent to {count} user(s).", "count": count}), 201


@admin_bp.delete("/notifications/<int:notif_id>")
@admin_required
def delete_notification(notif_id: int):
    notif = Notification.query.get(notif_id)
    if not notif:
        return jsonify({"error": "Notification not found."}), 404
    db.session.delete(notif)
    log_activity("ADMIN_NOTIFICATION_DELETED", f"Deleted notification #{notif_id}", user=current_user)
    db.session.commit()
    return jsonify({"message": "Notification deleted."})
