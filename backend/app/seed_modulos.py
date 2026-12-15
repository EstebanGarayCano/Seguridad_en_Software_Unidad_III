"""Datos semilla de los módulos de HealthSync. Cada responsable edita SOLO su función.

Deben ser idempotentes (se ejecutan en cada arranque): use INSERT IGNORE o compruebe antes.
Todo dato debe ser ficticio.
"""
import os
import struct
import zlib
from pathlib import Path

from .seguridad import hashear_password


def _password_semilla() -> str:
    password = os.environ.get("SEED_PASSWORD", "").strip()
    if not password:
        raise RuntimeError("SEED_PASSWORD es obligatorio para sembrar datos.")
    return password


def _tarjeta_semilla() -> str:
    def fragmento(tipo: bytes, datos: bytes) -> bytes:
        crc = zlib.crc32(tipo)
        crc = zlib.crc32(datos, crc)
        return struct.pack(">I", len(datos)) + tipo + datos + struct.pack(">I", crc)

    contenido = (
        b"\x89PNG\r\n\x1a\n"
        + fragmento(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
        + fragmento(b"IDAT", zlib.compress(b"\x00\x00\x00\x00\x00"))
        + fragmento(b"IEND", b"")
    )
    carpeta = Path(os.environ.get("UPLOAD_DIR", "/data/uploads")) / "tarjetas"
    carpeta.mkdir(parents=True, exist_ok=True)
    nombre = "tarjeta-semilla.png"
    (carpeta / nombre).write_bytes(contenido)
    return nombre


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
    existente = cursor.fetchone()
    if existente:
        cursor.execute(
            "UPDATE cuentas SET password_hash = %s WHERE id = %s",
            (hashear_password(_password_semilla()), existente[0]),
        )
    else:
        cursor.execute(
            "INSERT INTO cuentas (nombre, email, password_hash, rol, estado, fecha_nacimiento) "
            "VALUES (%s, %s, %s, 'profesional', 'pendiente', '1985-05-20')",
            ("Profesional Pendiente", email, hashear_password(_password_semilla())),
        )
        cursor.execute(
            "INSERT INTO perfiles_profesionales (cuenta_id, especialidad) VALUES (%s, 'Cardiología')",
            (cursor.lastrowid,),
        )


def sembrar_integracion(cursor):  # Jorge
    """Profesional pendiente con documentación completa para prevalidación estructural.

    La activación final requiere un administrador. La tarjeta es un archivo ficticio.
    """
    email = "profesional.robot@healthsync.test"
    tarjeta = _tarjeta_semilla()
    cursor.execute("SELECT id FROM cuentas WHERE email = %s", (email,))
    existente = cursor.fetchone()
    if existente:
        cursor.execute(
            "UPDATE cuentas SET password_hash = %s WHERE id = %s",
            (hashear_password(_password_semilla()), existente[0]),
        )
    else:
        cursor.execute(
            "INSERT INTO cuentas (nombre, email, password_hash, rol, estado, fecha_nacimiento) "
            "VALUES (%s, %s, %s, 'profesional', 'pendiente', '1988-03-15')",
            ("Profesional Robot", email, hashear_password(_password_semilla())),
        )
        cursor.execute(
            "INSERT INTO perfiles_profesionales (cuenta_id, especialidad, tarjeta_archivo, costo_consulta) "
            "VALUES (%s, 'Pediatría', 'tarjeta-ficticia.png', 20)",
            (cursor.lastrowid,),
        )
    cursor.execute(
        "UPDATE perfiles_profesionales SET tarjeta_archivo = %s, documentacion_validada = 0 "
        "WHERE cuenta_id = (SELECT id FROM cuentas WHERE email = %s)",
        (tarjeta, email),
    )


def _ids_por_email(cursor, *emails):
    marcas = ", ".join(["%s"] * len(emails))
    cursor.execute(f"SELECT email, id FROM cuentas WHERE email IN ({marcas})", emails)
    return dict(cursor.fetchall())


def sembrar_wearables(cursor):  # Carlos (completado en integración)
    """Un dispositivo por paciente y 24 h de métricas ficticias.

    La lectura más reciente de frecuencia cardíaca de Paciente Uno es 138 bpm (fuera de rango)
    para que el robot de alertas tenga algo que evaluar desde el primer arranque.
    Idempotente: solo inserta métricas si los pacientes no tienen ninguna.
    """
    from datetime import datetime, timedelta

    ids = _ids_por_email(cursor, "paciente1@healthsync.test", "paciente2@healthsync.test")
    pac1, pac2 = ids.get("paciente1@healthsync.test"), ids.get("paciente2@healthsync.test")
    if not (pac1 and pac2):
        return

    for paciente, nombre in ((pac1, "Reloj de prueba A"), (pac2, "Pulsera de prueba B")):
        cursor.execute("SELECT id FROM dispositivos WHERE paciente_id = %s LIMIT 1", (paciente,))
        if cursor.fetchone() is None:
            cursor.execute(
                "INSERT INTO dispositivos (paciente_id, nombre, tipo) VALUES (%s, %s, 'reloj')",
                (paciente, nombre),
            )

    # Solo en el primer arranque: si ya hay métricas, no se agregan más (evita nuevos disparos al reiniciar).
    cursor.execute("SELECT 1 FROM metricas WHERE paciente_id IN (%s, %s) LIMIT 1", (pac1, pac2))
    if cursor.fetchone():
        return

    # Fechas relativas a la hora del primer arranque, redondeadas a la hora.
    ahora = datetime.now().replace(minute=0, second=0, microsecond=0)
    filas = []
    for paciente, base_fc, base_spo2 in ((pac1, 72, 97), (pac2, 68, 96)):
        for h in range(24, 0, -1):
            momento = ahora - timedelta(hours=h)
            filas.append((paciente, "heart-rate", base_fc + (h % 7), "beats/min", momento))
            filas.append((paciente, "oxygen-saturation", base_spo2 - (h % 2), "%", momento))
        dia = ahora.replace(hour=0)
        filas.append((paciente, "step-count", 6500 if paciente == pac1 else 3200, "steps", dia))
        filas.append((paciente, "sleep-duration", 7 if paciente == pac1 else 5, "h", dia))
    # Lectura más reciente fuera de rango (dispara la alerta de Paciente Uno).
    filas.append((pac1, "heart-rate", 138, "beats/min", ahora))
    # Paciente Dos: oxígeno normal en la lectura más reciente (su alerta NO se dispara).
    filas.append((pac2, "oxygen-saturation", 97, "%", ahora))

    cursor.executemany(
        "INSERT IGNORE INTO metricas (paciente_id, tipo, valor, unidad, medido_en) VALUES (%s, %s, %s, %s, %s)",
        filas,
    )


def sembrar_consultas(cursor):  # Alejandro
    """Consultas de ejemplo (realizadas y agendadas) y consentimientos para probar el módulo.

    Idempotente: la restricción única (profesional_id, fecha_hora) hace que INSERT IGNORE no
    duplique, y el cobro solo se registra cuando la consulta se insertó de verdad.
    """
    cursor.execute(
        "SELECT email, id FROM cuentas WHERE email IN "
        "('paciente1@healthsync.test', 'paciente2@healthsync.test', "
        "'profesional1@healthsync.test', 'profesional2@healthsync.test')"
    )
    ids = dict(cursor.fetchall())
    pac1, pac2 = ids.get("paciente1@healthsync.test"), ids.get("paciente2@healthsync.test")
    pro1, pro2 = ids.get("profesional1@healthsync.test"), ids.get("profesional2@healthsync.test")
    if not all((pac1, pac2, pro1, pro2)):
        return  # el caso activo no es healthsync

    # (paciente, profesional, fecha_hora, estado, diagnóstico, notas). Datos ficticios.
    ejemplos = [
        (pac1, pro1, "2026-11-10 09:00:00", "realizada", "Control general sin hallazgos",
         "Paciente asintomático. Se recomienda actividad física regular y control en 6 meses."),
        (pac2, pro1, "2026-11-12 10:30:00", "realizada", "Insomnio leve",
         "Refiere dormir menos de 6 horas. Se revisan métricas de sueño del wearable; higiene del sueño."),
        # Cita ya ocurrida, pendiente de notas: para probar el registro de notas clínicas.
        (pac1, pro2, "2026-11-20 15:00:00", "agendada", None, None),
        (pac1, pro2, "2027-01-15 08:00:00", "agendada", None, None),
        (pac2, pro2, "2027-01-15 08:30:00", "agendada", None, None),
    ]
    for paciente, profesional, fecha, estado, diagnostico, notas in ejemplos:
        cursor.execute("SELECT costo_consulta FROM perfiles_profesionales WHERE cuenta_id = %s", (profesional,))
        fila = cursor.fetchone()
        costo = fila[0] if fila else 10
        cursor.execute(
            "INSERT IGNORE INTO consultas (paciente_id, profesional_id, fecha_hora, estado, costo_creditos, "
            "diagnostico_resumido, notas_clinicas) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (paciente, profesional, fecha, estado, costo, diagnostico, notas),
        )
        if cursor.rowcount == 1:  # solo si se insertó: cobro coherente con el libro de movimientos
            consulta_id = cursor.lastrowid
            cursor.execute("UPDATE cuentas SET creditos = creditos - %s WHERE id = %s", (costo, paciente))
            cursor.execute(
                "INSERT INTO movimientos_credito (cuenta_id, tipo, monto, referencia) VALUES (%s, 'consulta', %s, %s)",
                (paciente, -costo, f"consulta:{consulta_id}"),
            )

    # Paciente Uno autoriza a Profesional Uno a ver sus métricas y a recibir sus alertas.
    # Paciente Dos no autoriza nada: sirve para probar el 403 del acceso a métricas.
    for tipo in ("metricas", "alertas"):
        cursor.execute(
            "INSERT IGNORE INTO consentimientos (paciente_id, profesional_id, tipo, otorgado) VALUES (%s, %s, %s, 1)",
            (pac1, pro1, tipo),
        )


def sembrar_alertas(cursor):  # Samuel (completado en integración)
    """Alertas de ejemplo.

    - Paciente Uno: frecuencia cardíaca > 120, avisa a Profesional Uno (tiene consentimiento 'alertas').
      Con la lectura semilla de 138 bpm se dispara en el primer ciclo: 2 correos en Mailpit.
    - Paciente Dos: oxígeno < 90, sin aviso al profesional; no se dispara con los datos semilla.
    """
    ids = _ids_por_email(
        cursor, "paciente1@healthsync.test", "paciente2@healthsync.test", "profesional1@healthsync.test"
    )
    pac1, pac2 = ids.get("paciente1@healthsync.test"), ids.get("paciente2@healthsync.test")
    pro1 = ids.get("profesional1@healthsync.test")
    if not (pac1 and pac2 and pro1):
        return
    ejemplos = (
        (pac1, "heart-rate", "mayor", 120, 1, pro1),
        (pac2, "oxygen-saturation", "menor", 90, 0, None),
    )
    for paciente, metrica, operador, umbral, notificar, profesional in ejemplos:
        cursor.execute(
            "SELECT id FROM alertas WHERE paciente_id = %s AND metrica = %s AND operador = %s",
            (paciente, metrica, operador),
        )
        if cursor.fetchone() is None:
            cursor.execute(
                "INSERT INTO alertas (paciente_id, metrica, operador, umbral, notificar_profesional, profesional_id) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (paciente, metrica, operador, umbral, notificar, profesional),
            )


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
    # Orden: los créditos van antes que las consultas para que el libro de movimientos
    # tenga primero el saldo inicial (+100) y después los cobros de las consultas semilla.
    sembrar_base(cursor)
    sembrar_registro(cursor)
    sembrar_integracion(cursor)
    sembrar_creditos(cursor)
    sembrar_wearables(cursor)
    sembrar_consultas(cursor)
    sembrar_alertas(cursor)
