from flask import Blueprint, jsonify, request
from flask_login import current_user, login_user, logout_user
from app.extensions import bcrypt, db
from app.models import Claim, Item, User
from app.services.status_service import log_activity
from app.utils.security import active_login_required

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@auth_bp.post("/register")
def register():
    data = request.get_json(silent=True) or request.form
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    phone = (data.get("phone") or "").strip()

    if not name or len(name) < 2:
        return jsonify({"error": "Full name is required (at least 2 characters)."}), 400
    if not email or "@" not in email or "." not in email.split("@")[-1]:
        return jsonify({"error": "A valid email address is required."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters long."}), 400

    if User.query.filter_by(email=email).first():
        return jsonify({"error": "An account with this email already exists."}), 409

    pw_hash = bcrypt.generate_password_hash(password).decode("utf-8")
    user = User(
        name=name,
        email=email,
        password_hash=pw_hash,
        role="USER",
        phone=phone or None,
        enabled=True,
    )
    db.session.add(user)
    db.session.flush()
    log_activity("USER_REGISTERED", f"New user registered: {email}", user=user)
    db.session.commit()

    return (
        jsonify(
            {
                "message": "Registration successful. You can now sign in.",
                "user": user.to_dict(include_private=True),
            }
        ),
        201,
    )


@auth_bp.post("/login")
def login():
    data = request.get_json(silent=True) or request.form
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    user = User.query.filter_by(email=email).first()
    if not user or not bcrypt.check_password_hash(user.password_hash, password):
        return jsonify({"error": "Invalid email or password."}), 401

    if not user.enabled:
        return jsonify({"error": "Your account has been disabled by an administrator."}), 403

    login_user(user, remember=bool(data.get("remember")))
    log_activity("USER_LOGIN", f"User signed in: {user.email}", user=user)
    db.session.commit()

    return jsonify(
        {
            "authenticated": True,
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "role": user.role,
            "phone": user.phone or "",
        }
    )


@auth_bp.post("/logout")
def logout():
    if current_user.is_authenticated:
        log_activity("USER_LOGOUT", f"User signed out: {current_user.email}", user=current_user)
        db.session.commit()
    logout_user()
    return jsonify({"message": "Logged out successfully."})


@auth_bp.get("/me")
def me():
    if not current_user.is_authenticated or not current_user.enabled:
        return jsonify({"authenticated": False})
    return jsonify(
        {
            "authenticated": True,
            "id": current_user.id,
            "name": current_user.name,
            "email": current_user.email,
            "role": current_user.role,
            "phone": current_user.phone or "",
            "enabled": bool(current_user.enabled),
        }
    )


@auth_bp.put("/profile")
@active_login_required
def update_profile():
    data = request.get_json(silent=True) or request.form
    name = (data.get("name") or "").strip()
    phone = (data.get("phone") or "").strip()
    current_password = data.get("currentPassword") or ""
    new_password = data.get("newPassword") or ""

    if not name or len(name) < 2:
        return jsonify({"error": "Name must be at least 2 characters."}), 400

    current_user.name = name
    current_user.phone = phone or None

    if new_password:
        if len(new_password) < 6:
            return jsonify({"error": "New password must be at least 6 characters."}), 400
        if not current_password or not bcrypt.check_password_hash(current_user.password_hash, current_password):
            return jsonify({"error": "Current password is incorrect."}), 400
        current_user.password_hash = bcrypt.generate_password_hash(new_password).decode("utf-8")

    log_activity("PROFILE_UPDATED", f"User {current_user.email} updated profile", user=current_user)
    db.session.commit()

    return jsonify(
        {
            "message": "Profile updated successfully.",
            "user": current_user.to_dict(include_private=True),
        }
    )


@auth_bp.get("/my-items")
@active_login_required
def my_items():
    items = Item.query.filter_by(user_id=current_user.id).order_by(Item.created_at.desc()).all()
    return jsonify([it.to_dict(include_private=True) for it in items])


@auth_bp.get("/my-claims")
@active_login_required
def my_claims():
    submitted = Claim.query.filter_by(claimant_id=current_user.id).order_by(Claim.created_at.desc()).all()
    incoming = (
        Claim.query.join(Item, Claim.item_id == Item.id)
        .filter(Item.user_id == current_user.id)
        .order_by(Claim.created_at.desc())
        .all()
    )
    return jsonify(
        {
            "submitted": [c.to_dict(include_contact=False) for c in submitted],
            "incoming": [c.to_dict(include_contact=True) for c in incoming],
        }
    )
