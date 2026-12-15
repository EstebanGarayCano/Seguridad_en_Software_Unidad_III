"""Fábrica de la aplicación Flask."""
import hmac
import logging

from flask import Flask, jsonify, request
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.exceptions import HTTPException

from . import (
    db,
    rutas_alertas,
    rutas_auth,
    rutas_consultas,
    rutas_creditos,
    rutas_generales,
    rutas_internas,
    rutas_registro,
    rutas_wearables,
)
from .config import cargar_configuracion
from .seguridad import token_csrf, usuario_actual


def create_app() -> Flask:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    app = Flask(__name__)
    app.config.update(cargar_configuracion())
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    with app.app_context():
        db.asegurar_esquema_seguridad()

    app.register_blueprint(rutas_generales.bp)
    app.register_blueprint(rutas_auth.bp)
    app.register_blueprint(rutas_internas.bp)
    # Módulos de HealthSync (un archivo por módulo, ver CONTRIBUTING.md)
    for modulo in (rutas_registro, rutas_wearables, rutas_consultas, rutas_alertas, rutas_creditos):
        app.register_blueprint(modulo.bp)
    app.register_blueprint(rutas_registro.bp_interno)  # endpoints del robot de validación
    app.register_blueprint(rutas_alertas.bp_interno)
    app.teardown_appcontext(db.cerrar)

    @app.before_request
    def proteger_peticiones():
        if request.path.startswith("/api/"):
            usuario_actual()
        if request.method in {"GET", "HEAD", "OPTIONS"} or request.path.startswith("/api/internal/"):
            return None
        recibido = request.headers.get("X-CSRF-Token", "")
        esperado = token_csrf()
        if not recibido or not hmac.compare_digest(recibido, esperado):
            return jsonify(error="Token CSRF ausente o inválido."), 403
        return None

    @app.after_request
    def cors(respuesta):
        origen = request.headers.get("Origin")
        if origen and origen in app.config["CORS_ORIGINS"]:
            respuesta.headers["Access-Control-Allow-Origin"] = origen
            respuesta.headers["Access-Control-Allow-Credentials"] = "true"
            respuesta.headers["Access-Control-Allow-Headers"] = "Accept, Content-Type, X-CSRF-Token"
            respuesta.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
            respuesta.headers.add("Vary", "Origin")
        if request.path.startswith("/api/"):
            respuesta.headers["Cache-Control"] = "no-store"
        return respuesta

    @app.errorhandler(HTTPException)
    def error_http(error):
        return jsonify(error=error.description or error.name), error.code

    @app.errorhandler(Exception)
    def error_inesperado(error):
        app.logger.exception("Error no controlado")
        return jsonify(error="Ocurrió un error interno."), 500

    return app
