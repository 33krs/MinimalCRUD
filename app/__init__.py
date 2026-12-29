"""Inicializa Flask, extensiones de seguridad y registra los Blueprints."""
import os
from datetime import timedelta

from dotenv import load_dotenv
from flask import Flask, jsonify
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf import CSRFProtect

from .utils import load_settings, register_jinja_filters

load_dotenv()

jwt = JWTManager()
limiter = Limiter(key_func=get_remote_address, storage_uri=os.environ.get("RATELIMIT_STORAGE_URI", "memory://"))
csrf = CSRFProtect()


def create_app():
    app = Flask(__name__)

    app.config["SETTINGS"] = load_settings()

    app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]
    app.config["JWT_SECRET_KEY"] = os.environ["JWT_SECRET_KEY"]
    app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(
        minutes=int(os.environ.get("JWT_EXPIRES_MINUTES", 60))
    )

    # Cookies de sesión endurecidas (usadas por la capa web, no por la API JWT).
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = os.environ.get("FLASK_ENV") == "production"

    # Límite de tamaño de payload: mitiga DoS por payloads gigantes. 6 MB
    # porque el módulo de productos acepta subida de imágenes (el resto de
    # la API es JSON pequeño, muy por debajo de este límite).
    app.config["MAX_CONTENT_LENGTH"] = 6 * 1024 * 1024  # 6 MB

    jwt.init_app(app)
    limiter.init_app(app)
    csrf.init_app(app)
    register_jinja_filters(app)

    cors_origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
    CORS(app, resources={r"/api/*": {"origins": cors_origins}}, supports_credentials=False)

    from .api import api_bp
    from .routes import web_bp

    # La API es stateless (JWT en cabecera Authorization, sin cookies), por lo
    # que no es susceptible a CSRF clásico basado en cookies -> se exime del
    # CSRFProtect que sí protege los formularios de la capa web.
    csrf.exempt(api_bp)

    app.register_blueprint(api_bp, url_prefix="/api")
    app.register_blueprint(web_bp)

    from .cli import register_cli

    register_cli(app)

    @app.after_request
    def set_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @app.errorhandler(404)
    def not_found(_e):
        if _wants_json():
            return jsonify({"error": "Recurso no encontrado"}), 404
        return "Recurso no encontrado", 404

    @app.errorhandler(429)
    def rate_limited(_e):
        return jsonify({"error": "Demasiadas peticiones, intenta más tarde"}), 429

    @app.errorhandler(413)
    def payload_too_large(_e):
        mensaje = "El archivo o la petición supera el tamaño máximo permitido"
        if _wants_json():
            return jsonify({"error": mensaje}), 413
        return mensaje, 413

    @app.errorhandler(500)
    def server_error(_e):
        app.logger.exception("Error interno no controlado")
        if _wants_json():
            return jsonify({"error": "Error interno del servidor"}), 500
        return "Error interno del servidor", 500

    return app


def _wants_json():
    from flask import request

    return request.path.startswith("/api/")
