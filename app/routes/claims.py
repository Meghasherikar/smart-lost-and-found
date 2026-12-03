from datetime import datetime
from flask import Blueprint, jsonify, request
from flask_login import current_user
from app.extensions import db
from app.models import Claim, Item, User
from app.services.status_service import (
    create_notification,
    log_activity,
    record_status_change,
)
from app.utils.files import save_uploaded_image
from app.utils.security import active_login_required

claims_bp = Blueprint("claims", __name__, url_prefix="/api/claims")


@claims_bp.post("/<int:item_id>")
@active_login_required
def submit_claim(item_id: int):
    item = Item.query.get(item_id)
    if not item:
        return jsonify({"error": "Item not found."}), 404

    if item.user_id == current_user.id:
        return jsonify({"error": "You cannot submit an ownership claim on your own report."}), 400

    if item.status not in ("OPEN", "MATCHED", "CLAIM_PENDING"):
        return (
            jsonify({"error": f"This item is not accepting claims (current status: {item.status})."}),
            400,
        )

    existing_pending = Claim.query.filter_by(
        item_id=item.id, claimant_id=current_user.id, status="PENDING"
    ).first()
    if existing_pending:
        return jsonify({"error": "You already have a pending claim for this item."}), 409

    if request.content_type and "multipart/form-data" in request.content_type:
        data = request.form
        proof_file = request.files.get("proofImage") or request.files.get("file")
    else:
        data = request.get_json(silent=True) or {}
        proof_file = None

    verification_answer = (data.get("verificationAnswer") or "").strip()
    message = (data.get("message") or "").strip()

    if not verification_answer or len(verification_answer) < 5:
        return (
            jsonify({"error": "Please provide secret identifying details (at least 5 characters) to verify ownership."}),
            400,
        )

    proof_url = None
    if proof_file and proof_file.filename:
        try:
            proof_url = save_uploaded_image(proof_file, prefix=f"claim-item-{item.id}")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    claim = Claim(
        item_id=item.id,
        claimant_id=current_user.id,
        verification_answer=verification_answer,
        message=message or None,
        proof_image_url=proof_url,
        status="PENDING",
    )
    db.session.add(claim)
    db.session.flush()

    if item.status != "CLAIM_PENDING":
        record_status_change(
            item,
            "CLAIM_PENDING",
            changed_by_user=current_user,
            remarks=f"Ownership claim #{claim.id} submitted by {current_user.name}",
            notify_owner=False,
        )

    log_activity(
        "CLAIM_SUBMITTED",
        f"Claim #{claim.id} submitted by {current_user.name} for item #{item.id} ('{item.title}')",
        user=current_user,
        item_id=item.id,
    )

    if item.user_id:
        create_notification(
            user_id=item.user_id,
            item_id=item.id,
            event_type="CLAIM_SUBMITTED",
            title=f"New Claim Submitted on '{item.title}'",
            message=f"{current_user.name} submitted an ownership claim on your {item.report_type} report '{item.title}'.",
        )

    # Notify active admins
    admins = User.query.filter_by(role="ADMIN", enabled=True).all()
    for adm in admins:
        if adm.id not in (item.user_id, current_user.id):
            create_notification(
                user_id=adm.id,
                item_id=item.id,
                event_type="CLAIM_SUBMITTED",
                title=f"Claim Pending Review: '{item.title}'",
                message=f"{current_user.name} filed Claim #{claim.id} on item #{item.id} ('{item.title}').",
            )

    db.session.commit()
    return jsonify({"claim": claim.to_dict(include_contact=True), "claimId": claim.id}), 201


@claims_bp.post("/<int:claim_id>/proof")
@active_login_required
def upload_claim_proof(claim_id: int):
    claim = Claim.query.get(claim_id)
    if not claim:
        return jsonify({"error": "Claim not found."}), 404
    if not current_user.is_admin and claim.claimant_id != current_user.id:
        return jsonify({"error": "Not authorized."}), 403

    file_storage = request.files.get("file") or request.files.get("proofImage")
    try:
        proof_url = save_uploaded_image(file_storage, prefix=f"claim-proof-{claim.id}")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    claim.proof_image_url = proof_url
    log_activity("CLAIM_PROOF_UPLOADED", f"Proof image uploaded for claim #{claim.id}", user=current_user, item_id=claim.item_id)
    db.session.commit()
    return jsonify({"message": "Proof image uploaded.", "proofImageUrl": proof_url})


@claims_bp.post("/<int:claim_id>/review")
@active_login_required
def review_claim(claim_id: int):
    claim = Claim.query.get(claim_id)
    if not claim:
        return jsonify({"error": "Claim not found."}), 404

    item = claim.item
    if not current_user.is_admin and item.user_id != current_user.id:
        return jsonify({"error": "Only the item reporter or an administrator can review claims."}), 403

    if claim.status != "PENDING":
        return jsonify({"error": f"Claim has already been reviewed ({claim.status})."}), 400

    data = request.get_json(silent=True) or {}
    decision = (data.get("status") or request.args.get("status") or "").strip().upper()
    notes = (data.get("reviewNotes") or data.get("notes") or request.args.get("notes") or "").strip()

    if decision not in ("APPROVED", "REJECTED"):
        return jsonify({"error": "Decision status must be APPROVED or REJECTED."}), 400

    claim.status = decision
    claim.review_notes = notes or None
    claim.reviewed_by_id = current_user.id
    claim.reviewed_at = datetime.utcnow()

    if decision == "APPROVED":
        record_status_change(
            item,
            "CLAIMED",
            changed_by_user=current_user,
            remarks=f"Claim #{claim.id} approved. {notes}".strip(),
            notify_owner=False,
        )
        log_activity(
            "CLAIM_APPROVED",
            f"Claim #{claim.id} approved for item #{item.id} by {current_user.name}",
            user=current_user,
            item_id=item.id,
        )
        create_notification(
            user_id=claim.claimant_id,
            item_id=item.id,
            event_type="CLAIM_APPROVED",
            title=f"Claim Approved: '{item.title}'",
            message=f"Your ownership claim on '{item.title}' was approved! {notes}".strip(),
        )

        # Reject competing pending claims
        other_pending = Claim.query.filter(
            Claim.item_id == item.id,
            Claim.id != claim.id,
            Claim.status == "PENDING",
        ).all()
        for other in other_pending:
            other.status = "REJECTED"
            other.review_notes = "Another ownership claim was verified and approved for this item."
            other.reviewed_by_id = current_user.id
            other.reviewed_at = datetime.utcnow()
            create_notification(
                user_id=other.claimant_id,
                item_id=item.id,
                event_type="CLAIM_REJECTED",
                title=f"Claim Closed: '{item.title}'",
                message=f"Another ownership claim for '{item.title}' was verified and approved.",
            )
    else:
        log_activity(
            "CLAIM_REJECTED",
            f"Claim #{claim.id} rejected for item #{item.id} by {current_user.name}. Notes: {notes or 'N/A'}",
            user=current_user,
            item_id=item.id,
        )
        create_notification(
            user_id=claim.claimant_id,
            item_id=item.id,
            event_type="CLAIM_REJECTED",
            title=f"Claim Rejected: '{item.title}'",
            message=f"Your claim for '{item.title}' was not approved. {notes or 'Verification details did not match.'}",
        )
        remaining_pending = Claim.query.filter(
            Claim.item_id == item.id,
            Claim.id != claim.id,
            Claim.status == "PENDING",
        ).count()
        if remaining_pending == 0 and item.status == "CLAIM_PENDING":
            record_status_change(
                item,
                "OPEN",
                changed_by_user=current_user,
                remarks=f"Claim #{claim.id} rejected; item reopened for verification",
                notify_owner=False,
            )

    db.session.commit()
    return jsonify({"claim": claim.to_dict(include_contact=True), "itemStatus": item.status})


@claims_bp.get("/item/<int:item_id>")
@active_login_required
def get_item_claims(item_id: int):
    item = Item.query.get(item_id)
    if not item:
        return jsonify({"error": "Item not found."}), 404
    if not current_user.is_admin and item.user_id != current_user.id:
        return jsonify({"error": "Access denied."}), 403
    claims = Claim.query.filter_by(item_id=item.id).order_by(Claim.created_at.desc()).all()
    return jsonify([c.to_dict(include_contact=True) for c in claims])
