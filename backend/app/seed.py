"""Datos semilla. Se ejecuta una vez en cada arranque (servicio "seed").

Crea la cuenta de administrador (ADMIN_EMAIL / ADMIN_PASSWORD) y las cuentas
de prueba de casos/<caso>/caso.json, todas con SEED_PASSWORD. Si una cuenta ya
existe, no la modifica.

Agregue al final de main() los datos semilla de sus propios módulos
(saldos iniciales, agentes del catálogo, métricas de ejemplo...).
"""
import os
import sys
import time

import mysql.connector

from . import seed_modulos
from .config import cargar_caso, parametros_db
from .seguridad import hashear_password


def conectar(intentos: int = 30):
    for intento in range(1, intentos + 1):
        try:
            return mysql.connector.connect(**parametros_db(), autocommit=False)
        except mysql.connector.Error as error:
            print(f"[seed] Base de datos no disponible (intento {intento}): {error}", flush=True)
            time.sleep(2)
    raise SystemExit("[seed] No fue posible conectarse a la base de datos.")


def crear_cuenta(cursor, nombre: str, email: str, password: str, rol: str) -> bool:
    cursor.execute("SELECT id FROM cuentas WHERE email = %s", (email.lower(),))
    existente = cursor.fetchone()
    if existente:
        cursor.execute(
            "UPDATE cuentas SET password_hash = %s WHERE id = %s",
            (hashear_password(password), existente[0]),
        )
        return False
    cursor.execute(
        "INSERT INTO cuentas (nombre, email, password_hash, rol, estado, creditos) VALUES (%s, %s, %s, %s, 'activo', %s)",
        (nombre, email.lower(), hashear_password(password), rol, 100 if rol == "paciente" else 0),
    )
    return True


def main() -> int:
    caso = cargar_caso()
    seed_password = os.environ.get("SEED_PASSWORD", "").strip()
    admin_password = os.environ.get("ADMIN_PASSWORD", "").strip()
    if (
        len(seed_password) < 12
        or len(admin_password) < 12
        or seed_password == "prueba123"
        or admin_password == "admin123"
    ):
        raise SystemExit(
            "El seed requiere SEED_PASSWORD y ADMIN_PASSWORD fuertes; no se ejecutará sin ellos."
        )

    conn = conectar()
    cursor = conn.cursor()
    try:
        creadas = 0
        creadas += crear_cuenta(
            cursor,
            "Administrador",
            os.environ.get("ADMIN_EMAIL", "admin@plantilla.test"),
            admin_password,
            "admin",
        )
        # Segundo administrador (la ficha pide al menos dos cuentas por rol).
        creadas += crear_cuenta(
            cursor,
            "Administrador Dos",
            os.environ.get("ADMIN2_EMAIL", f"admin2@{caso['clave']}.test"),
            admin_password,
            "admin",
        )
        for cuenta in caso.get("cuentas_prueba", []):
            creadas += crear_cuenta(cursor, cuenta["nombre"], cuenta["email"], seed_password, cuenta["rol"])

        seed_modulos.sembrar(cursor)

        conn.commit()
        print(f"[seed] Caso '{caso['clave']}': {creadas} cuenta(s) nueva(s).", flush=True)
        return 0
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
