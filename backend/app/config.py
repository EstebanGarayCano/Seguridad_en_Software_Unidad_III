"""Carga de configuración desde variables de entorno."""
import json
import os
from datetime import timedelta
from pathlib import Path

RAIZ_CASOS = Path(__file__).resolve().parents[2] / "casos"


def _secreto_obligatorio(nombre: str, minimo: int) -> str:
    valor = os.environ.get(nombre, "").strip()
    conocidos = {"root", "plantilla-secreta", "worker-token", "simulada"}
    if not valor or len(valor) < minimo or valor in conocidos:
        raise RuntimeError(f"Falta la variable de entorno obligatoria {nombre}.")
    return valor


def _booleano(valor: str | None, predeterminado: bool) -> bool:
    if valor is None:
        return predeterminado
    normalizado = valor.strip().lower()
    if normalizado in {"1", "true", "yes", "on"}:
        return True
    if normalizado in {"0", "false", "no", "off"}:
        return False
    raise RuntimeError("SESSION_COOKIE_SECURE debe ser true o false.")


def cargar_caso() -> dict:
    """Lee casos/<caso>/caso.json: roles, cuentas de prueba y API externa."""
    caso = os.environ.get("CASO", "healthsync").lower()
    with open(RAIZ_CASOS / caso / "caso.json", encoding="utf-8") as archivo:
        datos = json.load(archivo)
    datos["clave"] = caso
    return datos


def parametros_db() -> dict:
    return {
        "host": os.environ.get("DB_HOST", "db"),
        "port": int(os.environ.get("DB_PORT", "3306")),
        "user": os.environ.get("DB_USER", "root"),
        "password": _secreto_obligatorio("MYSQL_ROOT_PASSWORD", 12),
        "database": os.environ.get("MYSQL_DATABASE", "app"),
        "connection_timeout": 5,
    }


def cargar_configuracion() -> dict:
    caso = cargar_caso()
    url_externa = os.environ.get("EXTERNAL_API_BASE_URL", "").strip() or caso["api_externa"]["url_simulador"]
    return {
        "SECRET_KEY": _secreto_obligatorio("SECRET_KEY", 32),
        "SESSION_COOKIE_NAME": "hs_sesion",
        "UPLOAD_DIR": os.environ.get("UPLOAD_DIR", "/data/uploads"),
        "MAX_CONTENT_LENGTH": 5 * 1024 * 1024,  # 5 MB por petición
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SECURE": _booleano(os.environ.get("SESSION_COOKIE_SECURE"), True),
        "SESSION_COOKIE_SAMESITE": "Lax",
        "PERMANENT_SESSION_LIFETIME": timedelta(days=30),
        "SESSION_REFRESH_EACH_REQUEST": False,
        "CASO": caso,
        "DB": parametros_db(),
        "WORKER_TOKEN": _secreto_obligatorio("WORKER_TOKEN", 24),
        "SMTP_HOST": os.environ.get("SMTP_HOST", "mailpit"),
        "SMTP_PORT": int(os.environ.get("SMTP_PORT", "1025")),
        "MAIL_FROM": os.environ.get("MAIL_FROM", f"no-responder@{caso['clave']}.test"),
        "EXTERNAL_API_BASE_URL": url_externa.rstrip("/"),
        "EXTERNAL_API_KEY": _secreto_obligatorio("EXTERNAL_API_KEY", 16),
        "CORS_ORIGINS": {
            origen.strip()
            for origen in os.environ.get("CORS_ORIGINS", "").split(",")
            if origen.strip()
        },
        "LOGIN_MAX_INTENTOS": max(1, int(os.environ.get("LOGIN_MAX_INTENTOS", "12"))),
        "LOGIN_VENTANA_SEGUNDOS": max(1, int(os.environ.get("LOGIN_VENTANA_SEGUNDOS", "300"))),
    }
