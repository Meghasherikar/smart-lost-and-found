from datetime import datetime
from flask import Blueprint, jsonify
from flask_login import current_user
from app.extensions import db
from app.models import Notification
from app.utils.security import active_login_required

notifications_bp = Blueprint("notifications", __name__, url_prefix="/api/notifications")


@notifications_bp.get("")
@active_login_required
def list_notifications():
    items = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
        .all()
    )
    return jsonify([n.to_dict() for n in items])


@notifications_bp.get("/unread-count")
def unread_count():
    if not current_user.is_authenticated or not current_user.enabled:
        return jsonify({"count": 0})
    count = Notification.query.filter_by(user_id=current_user.id, read_at=None).count()
    return jsonify({"count": count})


@notifications_bp.post("/<int:notif_id>/read")
@active_login_required
def mark_read(notif_id: int):
    notif = Notification.query.get(notif_id)
    if not notif:
        return jsonify({"error": "Notification not found."}), 404
    if notif.user_id != current_user.id and not current_user.is_admin:
        return jsonify({"error": "Access denied."}), 403
    if not notif.read_at:
        notif.read_at = datetime.utcnow()
        db.session.commit()
    return jsonify({"message": "Marked as read.", "notification": notif.to_dict()})


@notifications_bp.post("/read-all")
@active_login_required
def mark_all_read():
    now = datetime.utcnow()
    unread = Notification.query.filter_by(user_id=current_user.id, read_at=None).all()
    for n in unread:
        n.read_at = now
    db.session.commit()
    return jsonify({"message": "All notifications marked as read.", "count": len(unread)})
