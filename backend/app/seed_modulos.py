"""Datos semilla de los módulos de HealthSync. Cada responsable edita SOLO su función.

Deben ser idempotentes (se ejecutan en cada arranque): use INSERT IGNORE o compruebe antes.
Todo dato debe ser ficticio.
"""
import os

from .seguridad import hashear_password


def sembrar_base(cursor):
    # Perfil profesional para que el directorio funcione desde el primer arranque.
    cursor.execute(
        "INSERT IGNORE INTO perfiles_profesionales (cuenta_id, especialidad, costo_consulta) "
        "SELECT id, 'Medicina general', 20 FROM cuentas WHERE rol = 'profesional'"
    )


def sembrar_registro(cursor):  # Esteban
    """Fecha de nacimiento, códigos de referido conocidos y una solicitud pendiente para el panel admin."""
    cursor.execute("UPDATE cuentas SET fecha_nacimiento = '1990-01-01' WHERE fecha_nacimiento IS NULL")

    # Códigos de referido predecibles para las cuentas semilla (SEMILLA<id>), para poder probar referidos.
    cursor.execute("SELECT id FROM cuentas WHERE estado = 'activo' AND codigo_referido IS NULL")
    for (id_cuenta,) in cursor.fetchall():
        cursor.execute("UPDATE cuentas SET codigo_referido = %s WHERE id = %s", (f"SEMILLA{id_cuenta:02d}", id_cuenta))

    # Profesional pendiente SIN tarjeta: el robot no lo valida (documentación incompleta);
    # el administrador debe revisarlo en el panel.
    email = "profesional.pendiente@healthsync.test"
    cursor.execute("SELECT id FROM cuentas WHERE email = %s", (email,))
    if cursor.fetchone() is None:
        cursor.execute(
            "INSERT INTO cuentas (nombre, email, password_hash, rol, estado, fecha_nacimiento) "
            "VALUES (%s, %s, %s, 'profesional', 'pendiente', '1985-05-20')",
            ("Profesional Pendiente", email, hashear_password(os.environ.get("SEED_PASSWORD", "prueba123"))),
        )
        cursor.execute(
            "INSERT INTO perfiles_profesionales (cuenta_id, especialidad) VALUES (%s, 'Cardiología')",
            (cursor.lastrowid,),
        )


def sembrar_wearables(cursor):  # Carlos
    pass  # TODO: dispositivo y métricas de ejemplo para los pacientes de prueba


def sembrar_consultas(cursor):  # Alejandro
    pass  # TODO: consultas de ejemplo y consentimientos


def sembrar_alertas(cursor):  # Samuel
    pass  # TODO: alertas de ejemplo (p. ej. frecuencia cardíaca > 120)


def sembrar_creditos(cursor):  # Carlos
    """Registra una única apertura para los pacientes ficticios del caso."""
    from .config import cargar_caso

    for ejemplo in cargar_caso()["cuentas_prueba"]:
        if ejemplo["rol"] != "paciente":
            continue
        cursor.execute(
            "SELECT id, creditos FROM cuentas WHERE email = %s AND rol = 'paciente' FOR UPDATE",
            (ejemplo["email"],),
        )
        cuenta = cursor.fetchone()
        if not cuenta:
            continue
        cuenta_id, saldo = cuenta
        cursor.execute("SELECT id FROM movimientos_credito WHERE cuenta_id = %s LIMIT 1 FOR UPDATE", (cuenta_id,))
        if cursor.fetchone():
            continue
        # En volúmenes anteriores a 02-modulos.sql la nueva columna arrancó en cero.
        if saldo == 0:
            saldo = 100
            cursor.execute("UPDATE cuentas SET creditos = %s WHERE id = %s", (saldo, cuenta_id))
        cursor.execute(
            "INSERT INTO movimientos_credito (cuenta_id, tipo, monto, referencia) "
            "VALUES (%s, 'ajuste', %s, 'Saldo inicial de prueba')",
            (cuenta_id, saldo),
        )


def sembrar(cursor):
    sembrar_base(cursor)
    sembrar_registro(cursor)
    sembrar_wearables(cursor)
    sembrar_consultas(cursor)
    sembrar_alertas(cursor)
    sembrar_creditos(cursor)
