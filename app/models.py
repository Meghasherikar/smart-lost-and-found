from datetime import datetime, timezone
from flask_login import UserMixin
from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.BigInteger().with_variant(db.Integer, "sqlite"), primary_key=True, autoincrement=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(150), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="USER")
    phone = db.Column(db.String(30), nullable=True)
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    items = db.relationship("Item", back_populates="user", lazy="dynamic", foreign_keys="Item.user_id")
    claims = db.relationship("Claim", back_populates="claimant", lazy="dynamic", foreign_keys="Claim.claimant_id")
    notifications = db.relationship(
        "Notification", back_populates="user", lazy="dynamic", cascade="all, delete-orphan"
    )

    @property
    def is_active(self):
        return bool(self.enabled)

    @property
    def is_admin(self):
        return (self.role or "").upper() == "ADMIN"

    def to_dict(self, include_private: bool = False) -> dict:
        data = {
            "id": self.id,
            "name": self.name,
            "role": self.role,
            "enabled": bool(self.enabled),
            "createdAt": self.created_at.isoformat() if self.created_at else None,
        }
        if include_private:
            data["email"] = self.email
            data["phone"] = self.phone or ""
        return data


class Item(db.Model):
    __tablename__ = "items"

    id = db.Column(db.BigInteger().with_variant(db.Integer, "sqlite"), primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    report_type = db.Column(db.String(10), nullable=False, index=True)
    title = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(50), nullable=False, index=True)
    brand = db.Column(db.String(100), nullable=True)
    color = db.Column(db.String(50), nullable=True)
    description = db.Column(db.Text, nullable=True)
    location_name = db.Column(db.String(255), nullable=True)
    latitude = db.Column(db.Numeric(10, 7), nullable=True)
    longitude = db.Column(db.Numeric(10, 7), nullable=True)
    date_reported = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    status = db.Column(db.String(20), nullable=False, default="OPEN", index=True)
    distinctive_features = db.Column(db.Text, nullable=True)
    image_url = db.Column(db.String(500), nullable=True)
    qr_code = db.Column(db.String(255), nullable=True, unique=True, index=True)
    qr_image_url = db.Column(db.String(500), nullable=True)
    is_duplicate = db.Column(db.Boolean, nullable=False, default=False)
    duplicate_of_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("items.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    user = db.relationship("User", back_populates="items", foreign_keys=[user_id])
    claims = db.relationship("Claim", back_populates="item", cascade="all, delete-orphan", order_by="Claim.created_at.desc()")
    status_history = db.relationship(
        "ItemStatusHistory",
        back_populates="item",
        cascade="all, delete-orphan",
        order_by="ItemStatusHistory.created_at.desc()",
    )
    duplicate_flags = db.relationship(
        "DuplicateFlag",
        back_populates="item",
        foreign_keys="DuplicateFlag.item_id",
        cascade="all, delete-orphan",
    )

    def to_dict(self, include_private: bool = False) -> dict:
        data = {
            "id": self.id,
            "userId": self.user_id,
            "reporterName": self.user.name if self.user else "User",
            "reportType": self.report_type,
            "title": self.title,
            "category": self.category,
            "brand": self.brand or "",
            "color": self.color or "",
            "description": self.description or "",
            "locationName": self.location_name or "",
            "latitude": float(self.latitude) if self.latitude is not None else None,
            "longitude": float(self.longitude) if self.longitude is not None else None,
            "dateReported": self.date_reported.isoformat() if self.date_reported else None,
            "status": self.status,
            "imageUrl": self.image_url,
            "qrCode": self.qr_code,
            "qrImageUrl": self.qr_image_url or (f"/api/items/{self.id}/qr" if self.id else None),
            "isDuplicate": bool(self.is_duplicate),
            "duplicateOfId": self.duplicate_of_id,
            "createdAt": self.created_at.isoformat() if self.created_at else None,
        }
        # Protect secret identifying features and reporter private contact from public view
        if include_private:
            data["distinctiveFeatures"] = self.distinctive_features or ""
            if self.user:
                data["reporterEmail"] = self.user.email
                data["reporterPhone"] = self.user.phone or ""
        return data


class Claim(db.Model):
    __tablename__ = "claims"

    id = db.Column(db.BigInteger().with_variant(db.Integer, "sqlite"), primary_key=True, autoincrement=True)
    item_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    claimant_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    message = db.Column(db.Text, nullable=True)
    verification_answer = db.Column(db.Text, nullable=False)
    proof_image_url = db.Column(db.String(500), nullable=True)
    status = db.Column(db.String(20), nullable=False, default="PENDING", index=True)
    review_notes = db.Column(db.Text, nullable=True)
    reviewed_by_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    item = db.relationship("Item", back_populates="claims")
    claimant = db.relationship("User", back_populates="claims", foreign_keys=[claimant_id])
    reviewer = db.relationship("User", foreign_keys=[reviewed_by_id])

    def to_dict(self, include_contact: bool = False) -> dict:
        data = {
            "id": self.id,
            "itemId": self.item_id,
            "itemTitle": self.item.title if self.item else "",
            "itemReportType": self.item.report_type if self.item else "",
            "itemCategory": self.item.category if self.item else "",
            "itemStatus": self.item.status if self.item else "",
            "claimantId": self.claimant_id,
            "claimantName": self.claimant.name if self.claimant else "",
            "message": self.message or "",
            "verificationAnswer": self.verification_answer or "",
            "proofImageUrl": self.proof_image_url,
            "status": self.status,
            "reviewNotes": self.review_notes or "",
            "reviewedByName": self.reviewer.name if self.reviewer else None,
            "reviewedAt": self.reviewed_at.isoformat() if self.reviewed_at else None,
            "createdAt": self.created_at.isoformat() if self.created_at else None,
        }
        if include_contact and self.claimant:
            data["claimantEmail"] = self.claimant.email
            data["claimantPhone"] = self.claimant.phone or ""
        return data


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.BigInteger().with_variant(db.Integer, "sqlite"), primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    item_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("items.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type = db.Column(db.String(40), nullable=False, default="GENERAL")
    title = db.Column(db.String(150), nullable=False)
    message = db.Column(db.Text, nullable=False)
    read_at = db.Column(db.DateTime, nullable=True, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="notifications")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "userId": self.user_id,
            "itemId": self.item_id,
            "eventType": self.event_type,
            "title": self.title,
            "message": self.message,
            "isRead": self.read_at is not None,
            "readAt": self.read_at.isoformat() if self.read_at else None,
            "createdAt": self.created_at.isoformat() if self.created_at else None,
        }


class ItemStatusHistory(db.Model):
    __tablename__ = "item_status_history"

    id = db.Column(db.BigInteger().with_variant(db.Integer, "sqlite"), primary_key=True, autoincrement=True)
    item_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    previous_status = db.Column(db.String(20), nullable=True)
    new_status = db.Column(db.String(20), nullable=False)
    changed_by_user_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    changed_by_name = db.Column(db.String(100), nullable=False, default="System")
    remarks = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    item = db.relationship("Item", back_populates="status_history")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "itemId": self.item_id,
            "previousStatus": self.previous_status,
            "newStatus": self.new_status,
            "changedByUserId": self.changed_by_user_id,
            "changedByName": self.changed_by_name,
            "remarks": self.remarks or "",
            "createdAt": self.created_at.isoformat() if self.created_at else None,
        }


class ActivityLog(db.Model):
    __tablename__ = "activity_logs"

    id = db.Column(db.BigInteger().with_variant(db.Integer, "sqlite"), primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    actor_name = db.Column(db.String(100), nullable=False, default="System")
    item_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("items.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    action = db.Column(db.String(50), nullable=False, index=True)
    details = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "userId": self.user_id,
            "actorName": self.actor_name,
            "itemId": self.item_id,
            "action": self.action,
            "details": self.details or "",
            "createdAt": self.created_at.isoformat() if self.created_at else None,
        }


class DuplicateFlag(db.Model):
    __tablename__ = "duplicate_flags"

    id = db.Column(db.BigInteger().with_variant(db.Integer, "sqlite"), primary_key=True, autoincrement=True)
    item_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    suspected_duplicate_of_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("items.id", ondelete="SET NULL"),
        nullable=True,
    )
    similarity_score = db.Column(db.Integer, nullable=False)
    reason = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(30), nullable=False, default="PENDING_REVIEW", index=True)
    reviewed_by_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    item = db.relationship("Item", back_populates="duplicate_flags", foreign_keys=[item_id])
    original_item = db.relationship("Item", foreign_keys=[suspected_duplicate_of_id])
    reviewer = db.relationship("User", foreign_keys=[reviewed_by_id])

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "itemId": self.item_id,
            "itemTitle": self.item.title if self.item else "",
            "itemReportType": self.item.report_type if self.item else "",
            "itemCategory": self.item.category if self.item else "",
            "itemStatus": self.item.status if self.item else "",
            "suspectedDuplicateOfId": self.suspected_duplicate_of_id,
            "originalTitle": self.original_item.title if self.original_item else None,
            "similarityScore": self.similarity_score,
            "reason": self.reason or "",
            "status": self.status,
            "reviewedByName": self.reviewer.name if self.reviewer else None,
            "reviewedAt": self.reviewed_at.isoformat() if self.reviewed_at else None,
            "createdAt": self.created_at.isoformat() if self.created_at else None,
        }
