from flask import Flask, jsonify, render_template, request
from config import Config
from app.extensions import bcrypt, db, login_manager


def create_app(config_class=Config, init_db: bool = True, seed_data: bool = False):
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )
    app.config.from_object(config_class)

    db.init_app(app)
    bcrypt.init_app(app)
    login_manager.init_app(app)

    from app.models import User

    @login_manager.user_loader
    def load_user(user_id):
        try:
            user = db.session.get(User, int(user_id))
            if user and user.enabled:
                return user
            return None
        except Exception:
            return None

    from app.routes.admin import admin_bp
    from app.routes.auth import auth_bp
    from app.routes.claims import claims_bp
    from app.routes.items import items_bp
    from app.routes.notifications import notifications_bp
    from app.routes.pages import pages_bp

    app.register_blueprint(pages_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(items_bp)
    app.register_blueprint(claims_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(admin_bp)

    @app.errorhandler(404)
    def not_found(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Resource not found."}), 404
        return render_template("item_not_found.html", active_page="browse", code="404"), 404

    @app.errorhandler(413)
    def file_too_large(err):
        return jsonify({"error": "Uploaded file exceeds the 15MB size limit."}), 413

    @app.errorhandler(500)
    def internal_error(err):
        db.session.rollback()
        if request.path.startswith("/api/"):
            return jsonify({"error": "An unexpected server error occurred."}), 500
        return "Internal Server Error", 500

    if init_db:
        with app.app_context():
            from app import models  # noqa: F401
            db.create_all()
            if seed_data:
                from app.services.seed_service import seed_initial_data
                seed_initial_data(app)

    return app
