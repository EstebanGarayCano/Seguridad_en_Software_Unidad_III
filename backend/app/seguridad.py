"""Utilidades de autenticación y autorización."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import abort, current_app, g, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from .db import confirmar, consultar, ejecutar


def token_csrf():
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_urlsafe(32)
    return session["_csrf_token"]


def _sid_hash() -> str | None:
    sid = session.get("sid")
    return hashlib.sha256(sid.encode()).hexdigest() if isinstance(sid, str) else None


def crear_sesion(cuenta: dict):
    session.clear()
    sid = secrets.token_urlsafe(32)
    expira = datetime.utcnow() + current_app.config["PERMANENT_SESSION_LIFETIME"]
    ejecutar(
        "INSERT INTO sesiones (sid_hash, cuenta_id, expira_en) VALUES (%s, %s, %s)",
        (hashlib.sha256(sid.encode()).hexdigest(), cuenta["id"], expira),
    )
    confirmar()
    session.permanent = True
    session["sid"] = sid
    session["id_cuenta"] = cuenta["id"]
    session["_csrf_token"] = secrets.token_urlsafe(32)
    return session["_csrf_token"]


def revocar_sesion():
    sid_hash = _sid_hash()
    if sid_hash:
        ejecutar(
            "UPDATE sesiones SET revocada_en = UTC_TIMESTAMP() "
            "WHERE sid_hash = %s AND revocada_en IS NULL",
            (sid_hash,),
        )
        confirmar()
    session.clear()


def usuario_actual():
    if "usuario_actual" in g:
        return g.usuario_actual
    sid_hash = _sid_hash()
    if sid_hash is None:
        g.usuario_actual = None
        return None
    fila = consultar(
        "SELECT c.id, c.nombre, c.email, c.rol "
        "FROM sesiones s JOIN cuentas c ON c.id = s.cuenta_id "
        "WHERE s.sid_hash = %s AND s.revocada_en IS NULL "
        "AND s.expira_en > UTC_TIMESTAMP() AND c.estado = 'activo'",
        (sid_hash,),
        uno=True,
    )
    if not fila:
        session.clear()
        g.usuario_actual = None
        return None
    g.usuario_actual = dict(fila)
    session["id_cuenta"] = fila["id"]
    return g.usuario_actual


def login_requerido(vista):
    @wraps(vista)
    def envoltura(*args, **kwargs):
        if usuario_actual() is None:
            abort(401)
        return vista(*args, **kwargs)

    return envoltura


def rol_requerido(*roles):
    """Uso: @rol_requerido("admin") debajo de la definición de la ruta."""

    def decorador(vista):
        @wraps(vista)
        def envoltura(*args, **kwargs):
            usuario = usuario_actual()
            if usuario is None:
                abort(401)
            if usuario["rol"] not in roles:
                abort(403)
            return vista(*args, **kwargs)

        return envoltura

    return decorador


def token_worker_requerido(vista):
    """Para endpoints que solo debe llamar el robot C++ (encabezado X-Internal-Token)."""

    @wraps(vista)
    def envoltura(*args, **kwargs):
        recibido = request.headers.get("X-Internal-Token", "")
        esperado = current_app.config["WORKER_TOKEN"]
        if not recibido or not hmac.compare_digest(recibido, esperado):
            abort(401)
        return vista(*args, **kwargs)

    return envoltura


def hashear_password(password: str) -> str:
    return generate_password_hash(password, method="scrypt")


def verificar_password(hash_guardado: str, password: str) -> bool:
    if hash_guardado.startswith(("scrypt:", "pbkdf2:")):
        return check_password_hash(hash_guardado, password)
    return False


def _clave_intento(email: str) -> str:
    ip = request.remote_addr or "desconocida"
    return hashlib.sha256(f"{ip}\0{email.strip().lower()}".encode()).hexdigest()


def ingreso_bloqueado(email: str) -> bool:
    ejecutar("DELETE FROM intentos_ingreso WHERE expira_en <= UTC_TIMESTAMP()")
    confirmar()
    fila = consultar(
        "SELECT intentos FROM intentos_ingreso WHERE clave = %s AND expira_en > UTC_TIMESTAMP()",
        (_clave_intento(email),),
        uno=True,
    )
    return bool(fila and fila["intentos"] >= current_app.config["LOGIN_MAX_INTENTOS"])


def registrar_fallo_ingreso(email: str):
    segundos = current_app.config["LOGIN_VENTANA_SEGUNDOS"]
    ejecutar(
        "INSERT INTO intentos_ingreso (clave, intentos, expira_en) "
        "VALUES (%s, 1, DATE_ADD(UTC_TIMESTAMP(), INTERVAL %s SECOND)) "
        "ON DUPLICATE KEY UPDATE "
        "intentos = IF(expira_en <= UTC_TIMESTAMP(), 1, intentos + 1), "
        "expira_en = IF(expira_en <= UTC_TIMESTAMP(), DATE_ADD(UTC_TIMESTAMP(), INTERVAL %s SECOND), expira_en)",
        (_clave_intento(email), segundos, segundos),
    )
    confirmar()


def limpiar_ingresos(email: str):
    ejecutar("DELETE FROM intentos_ingreso WHERE clave = %s", (_clave_intento(email),))
    confirmar()
