"""Acceso a la base de datos.

    consultar("SELECT * FROM cuentas WHERE id = %s", (id_cuenta,), uno=True)
    ejecutar("UPDATE cuentas SET nombre = %s WHERE id = %s", (nombre, id_cuenta))
    confirmar()
"""
import mysql.connector
from flask import current_app, g


def conexion():
    if "db" not in g:
        g.db = mysql.connector.connect(**current_app.config["DB"], autocommit=False)
    return g.db


def cerrar(_excepcion=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def consultar(sql: str, parametros: tuple = (), uno: bool = False):
    cursor = conexion().cursor(dictionary=True)
    try:
        cursor.execute(sql, parametros)
        return cursor.fetchone() if uno else cursor.fetchall()
    finally:
        cursor.close()


def ejecutar(sql: str, parametros: tuple = ()) -> int:
    """Ejecuta INSERT/UPDATE/DELETE. Devuelve el id insertado (si aplica)."""
    cursor = conexion().cursor()
    try:
        cursor.execute(sql, parametros)
        return cursor.lastrowid
    finally:
        cursor.close()


def confirmar():
    conexion().commit()


def asegurar_esquema_seguridad():
    """Crea los controles de autenticación también en volúmenes anteriores."""
    sentencias = (
        """
        CREATE TABLE IF NOT EXISTS sesiones (
            id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
            sid_hash CHAR(64) NOT NULL,
            cuenta_id BIGINT UNSIGNED NOT NULL,
            creada_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            expira_en DATETIME NOT NULL,
            revocada_en DATETIME NULL,
            CONSTRAINT uq_sesiones_sid_hash UNIQUE (sid_hash),
            CONSTRAINT fk_sesiones_cuenta FOREIGN KEY (cuenta_id) REFERENCES cuentas(id) ON DELETE CASCADE,
            INDEX ix_sesiones_vigencia (cuenta_id, expira_en, revocada_en)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
        """,
        """
        CREATE TABLE IF NOT EXISTS intentos_ingreso (
            clave CHAR(64) PRIMARY KEY,
            intentos INT UNSIGNED NOT NULL,
            expira_en DATETIME NOT NULL,
            INDEX ix_intentos_expira (expira_en)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
        """,
    )
    cursor = conexion().cursor()
    try:
        for sentencia in sentencias:
            cursor.execute(sentencia)
        cursor.execute(
            "SELECT COUNT(*) AS existe FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'perfiles_profesionales' "
            "AND COLUMN_NAME = 'documentacion_validada'"
        )
        if cursor.fetchone()[0] == 0:
            try:
                cursor.execute(
                    "ALTER TABLE perfiles_profesionales "
                    "ADD COLUMN documentacion_validada TINYINT(1) NOT NULL DEFAULT 0"
                )
            except mysql.connector.Error as error:
                if error.errno != 1060:
                    raise
        conexion().commit()
    finally:
        cursor.close()
