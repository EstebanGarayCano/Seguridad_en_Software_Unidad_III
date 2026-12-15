import hashlib
import os
import sys
from pathlib import Path

import pytest
from werkzeug.security import generate_password_hash


RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "backend"))


class BaseFalsa:
    def __init__(self):
        self.cuentas = {
            "usuario@healthsync.test": {
                "id": 1,
                "nombre": "Usuario",
                "email": "usuario@healthsync.test",
                "password_hash": generate_password_hash("Password123!", method="scrypt"),
                "rol": "paciente",
                "estado": "activo",
            }
        }
        self.sesiones = {}
        self.intentos = {}

    @staticmethod
    def cuenta_por_id(cuenta_id):
        if cuenta_id == 1:
            return {"id": 1, "nombre": "Usuario", "email": "usuario@healthsync.test", "rol": "paciente"}
        return None

    def consultar(self, sql, parametros=(), uno=False):
        sql = " ".join(sql.split())
        if "FROM sesiones s JOIN cuentas" in sql:
            sesion = self.sesiones.get(parametros[0])
            if sesion and not sesion["revocada"] and (cuenta := self.cuenta_por_id(sesion["cuenta_id"])):
                return cuenta if uno else [cuenta]
            return None if uno else []
        if "FROM cuentas WHERE email = %s" in sql:
            cuenta = self.cuentas.get(parametros[0])
            return cuenta if uno else ([cuenta] if cuenta else [])
        if "FROM intentos_ingreso" in sql:
            fila = self.intentos.get(parametros[0])
            return {"intentos": fila} if fila else None
        raise AssertionError(f"Consulta inesperada en prueba: {sql}")

    def ejecutar(self, sql, parametros=()):
        sql = " ".join(sql.split())
        if sql.startswith("INSERT INTO sesiones"):
            self.sesiones[parametros[0]] = {"cuenta_id": parametros[1], "revocada": False}
            return 1
        if sql.startswith("UPDATE sesiones SET revocada_en"):
            if parametros[0] in self.sesiones:
                self.sesiones[parametros[0]]["revocada"] = True
            return 0
        if sql.startswith("INSERT INTO intentos_ingreso"):
            self.intentos[parametros[0]] = self.intentos.get(parametros[0], 0) + 1
            return 0
        if sql.startswith("DELETE FROM intentos_ingreso"):
            if parametros:
                self.intentos.pop(parametros[0], None)
            return 0
        raise AssertionError(f"Ejecución inesperada en prueba: {sql}")

    def activar_sesion(self, sid, csrf):
        resumen = hashlib.sha256(sid.encode()).hexdigest()
        self.sesiones[resumen] = {"cuenta_id": 1, "revocada": False}
        return {"sid": sid, "id_cuenta": 1, "_csrf_token": csrf}


@pytest.fixture
def app(monkeypatch):
    valores = {
        "CASO": "healthsync",
        "SECRET_KEY": "test-secret-key-which-is-long-enough-123456",
        "MYSQL_ROOT_PASSWORD": "test-db-password",
        "WORKER_TOKEN": "test-worker-token-which-is-long-enough",
        "EXTERNAL_API_KEY": "test-external-token-which-is-long-enough",
        "SESSION_COOKIE_SECURE": "false",
    }
    for clave, valor in valores.items():
        monkeypatch.setenv(clave, valor)

    from app import db, rutas_auth, rutas_generales, seguridad

    falsa = BaseFalsa()
    monkeypatch.setattr(db, "asegurar_esquema_seguridad", lambda: None)
    monkeypatch.setattr(seguridad, "consultar", falsa.consultar)
    monkeypatch.setattr(seguridad, "ejecutar", falsa.ejecutar)
    monkeypatch.setattr(seguridad, "confirmar", lambda: None)
    monkeypatch.setattr(rutas_auth, "consultar", falsa.consultar)
    monkeypatch.setattr(rutas_auth, "ejecutar", falsa.ejecutar)
    monkeypatch.setattr(rutas_auth, "confirmar", lambda: None)
    monkeypatch.setattr(rutas_generales, "consultar", falsa.consultar)

    from app import create_app

    aplicacion = create_app()
    aplicacion.config.update(TESTING=True)
    aplicacion.extensions["base_falsa"] = falsa
    return aplicacion


@pytest.fixture
def cliente(app):
    return app.test_client()
