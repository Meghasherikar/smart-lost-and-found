import os
import pymysql
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def ensure_mysql_database():
    """Create the configured new MySQL database safely if it does not exist yet."""
    host = os.getenv("MYSQL_HOST", "localhost")
    port = int(os.getenv("MYSQL_PORT", "3306"))
    database = os.getenv("MYSQL_DATABASE", "smart_lost_found_v2")
    username = os.getenv("MYSQL_USERNAME", "root")
    password = os.getenv("MYSQL_PASSWORD", "")

    conn = pymysql.connect(
        host=host,
        port=port,
        user=username,
        password=password,
        charset="utf8mb4",
        autocommit=True,
    )
    try:
        with conn.cursor() as cur:
            safe_db = database.replace("`", "")
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{safe_db}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
    finally:
        conn.close()


def apply_safe_migrations(app):
    """Run non-destructive schema creation and safe column additions."""
    from sqlalchemy import inspect, text
    from app.extensions import db

    with app.app_context():
        db.create_all()
        inspector = inspect(db.engine)

        # Safely add any new columns if inspecting an existing table
        if "items" in inspector.get_table_names():
            cols = {c["name"] for c in inspector.get_columns("items")}
            if "qr_image_url" not in cols:
                db.session.execute(text("ALTER TABLE items ADD COLUMN qr_image_url VARCHAR(500) NULL"))
            if "updated_at" not in cols:
                db.session.execute(
                    text("ALTER TABLE items ADD COLUMN updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP")
                )
            db.session.commit()

        if "claims" in inspector.get_table_names():
            cols = {c["name"] for c in inspector.get_columns("claims")}
            if "reviewed_by_id" not in cols:
                db.session.execute(text("ALTER TABLE claims ADD COLUMN reviewed_by_id BIGINT NULL"))
            db.session.commit()

        if "notifications" in inspector.get_table_names():
            cols = {c["name"] for c in inspector.get_columns("notifications")}
            if "item_id" not in cols:
                db.session.execute(text("ALTER TABLE notifications ADD COLUMN item_id BIGINT NULL"))
            if "event_type" not in cols:
                db.session.execute(
                    text("ALTER TABLE notifications ADD COLUMN event_type VARCHAR(40) NOT NULL DEFAULT 'GENERAL'")
                )
            db.session.commit()


if __name__ == "__main__":
    ensure_mysql_database()
    from app import create_app
    from config import Config

    flask_app = create_app(Config, init_db=False)
    apply_safe_migrations(flask_app)
    print("Database and non-destructive schema migrations applied successfully.")
