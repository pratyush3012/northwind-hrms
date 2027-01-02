"""Northwind Labs HRMS portal."""
import os
from pathlib import Path

from flask import Flask

from .config import INSTANCE_DIR, SEED_DIR, get_secret_key, load_dotenv


def create_app(test_config: dict | None = None) -> Flask:
    load_dotenv()
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=get_secret_key(),
        DATABASE=os.environ.get("HRMS_DATABASE", str(INSTANCE_DIR / "hrms.db")),
        SEED_DIR=os.environ.get("HRMS_SEED_DIR", str(SEED_DIR)),
        DEMO_PASSWORD=os.environ.get("DEMO_PASSWORD", "northwind123"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=3 * 1024 * 1024,   # a 2 MB resume plus the rest of the form
    )
    from . import security
    security.init_app(app)
    if test_config:
        app.config.update(test_config)

    from . import db
    db.init_database(app)
    app.teardown_appcontext(db.close_db)

    from .auth import bp as auth_bp, load_user
    from .api import bp as api_bp
    from .pages import bp as pages_bp
    from .pages_more import bp as more_bp
    from .pages_hiring import bp as hiring_bp
    from .pages_time import bp as time_bp
    from .pages_claims import bp as claims_bp
    from .pages_life import bp as life_bp
    from .pages_perf import bp as perf_bp

    app.before_request(load_user)
    app.register_blueprint(auth_bp)
    app.register_blueprint(pages_bp)
    app.register_blueprint(more_bp)
    app.register_blueprint(hiring_bp)
    app.register_blueprint(time_bp)
    app.register_blueprint(claims_bp)
    app.register_blueprint(life_bp)
    app.register_blueprint(perf_bp)
    from .pages_finance import bp as finance_bp
    app.register_blueprint(finance_bp)
    from .pages_payroll import bp as payroll_bp
    app.register_blueprint(payroll_bp)
    app.register_blueprint(api_bp, url_prefix="/api")
    from .api_erp import bp as api_erp_bp, load_token_user
    app.register_blueprint(api_erp_bp, url_prefix="/api")
    app.before_request(load_token_user)

    @app.get("/health")
    def health():
        """For uptime monitors: no login, no secrets, one tiny database check."""
        from .db import get_db
        try:
            get_db().execute("SELECT 1").fetchone()
            db_ok = True
        except Exception:  # noqa: BLE001
            db_ok = False
        resp = app.response_class('{"status": "ok", "db": %s}' % ("true" if db_ok else "false"),
                                  status=200 if db_ok else 503, mimetype="application/json")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    from .pages import register_filters
    register_filters(app)
    return app
