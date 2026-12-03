from datetime import datetime
from app.extensions import db
from app.models import Notification
from app.utils.constants import ALLOWED_STATUS_TRANSITIONS


def create_notification(
    user_id: int,
    title: str,
    message: str,
    event_type: str = "GENERAL",
    item_id: int | None = None,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        item_id=item_id,
        event_type=event_type,
        title=title[:150],
        message=message,
    )
    db.session.add(notif)
    return notif


def validate_status_transition(current_status: str, new_status: str) -> tuple[bool, str]:
    curr = (current_status or "").upper()
    nxt = (new_status or "").upper()
    if nxt not in ALLOWED_STATUS_TRANSITIONS:
        return False, f"Invalid target status '{new_status}'."
    if curr == nxt:
        return False, f"Item is already in '{curr}' status."
    allowed = ALLOWED_STATUS_TRANSITIONS.get(curr, set())
    if nxt not in allowed:
        allowed_str = ", ".join(sorted(allowed)) if allowed else "none (terminal state)"
        return (
            False,
            f"Transition from {curr} to {nxt} is not permitted. Allowed next statuses: {allowed_str}.",
        )
    return True, ""


def record_status_change(
    item,
    new_status: str,
    changed_by_user=None,
    changed_by_name: str = "System",
    remarks: str = "",
    notify_owner: bool = False,
):
    from app.models import ActivityLog, ItemStatusHistory

    prev = item.status
    nxt = new_status.upper()
    item.status = nxt

    actor_name = changed_by_user.name if changed_by_user else changed_by_name
    actor_id = changed_by_user.id if changed_by_user else None

    history = ItemStatusHistory(
        item_id=item.id,
        previous_status=prev,
        new_status=nxt,
        changed_by_user_id=actor_id,
        changed_by_name=actor_name,
        remarks=remarks or f"Status transitioned from {prev or 'NONE'} to {nxt}",
    )
    db.session.add(history)

    log = ActivityLog(
        user_id=actor_id,
        actor_name=actor_name,
        item_id=item.id,
        action="STATUS_UPDATED" if prev else "ITEM_REPORTED",
        details=f"Item #{item.id} ({item.title}): {prev or 'NEW'} -> {nxt}. {remarks or ''}".strip(),
    )
    db.session.add(log)

    if notify_owner and item.user_id and prev and prev != nxt:
        create_notification(
            user_id=item.user_id,
            item_id=item.id,
            event_type="STATUS_UPDATED",
            title=f"Item Status Updated: {nxt}",
            message=f"Your {item.report_type} report '{item.title}' moved from {prev} to {nxt}. {remarks or ''}".strip(),
        )
    return history


def log_activity(action: str, details: str, user=None, item_id: int | None = None):
    from app.models import ActivityLog

    entry = ActivityLog(
        user_id=user.id if user else None,
        actor_name=user.name if user else "System",
        item_id=item_id,
        action=action,
        details=details,
    )
    db.session.add(entry)
    return entry
