"""Consultas virtuales: agenda, cobro en créditos, consentimiento, notas clínicas, historial.
Responsable: Alejandro.
Tablas: consultas, consentimientos, cuentas.creditos y movimientos_credito
(ver database/init/02-modulos.sql).

Decisiones de seguridad del módulo (resumen; detalle en NOTAS_SEGURIDAD.md):
- La identidad del paciente o del profesional sale SIEMPRE de la sesión, nunca del cuerpo
  de la petición. El costo de la consulta lo fija el servidor desde perfiles_profesionales.
- Cada consulta solo la ve quien participa en ella (paciente o profesional). Si no participa,
  la respuesta es 404, para no revelar que el identificador existe.
- El cobro se hace en una transacción con bloqueo de fila (SELECT ... FOR UPDATE) sobre la
  cuenta del paciente: dos reservas simultáneas no pueden dejar el saldo negativo.
- La restricción única (profesional_id, fecha_hora) impide la doble reserva de un horario.
- Las métricas del paciente solo se entregan al profesional de una consulta no cancelada
  y con consentimiento 'metricas' vigente. Todo el SQL va parametrizado.
- Los errores de base de datos se registran en el log y al cliente se le devuelve un mensaje
  genérico, sin traza.
"""
from datetime import datetime, timedelta, timezone

import mysql.connector
from flask import Blueprint, abort, current_app, jsonify, request

from . import correo
from .db import conexion, confirmar, consultar, ejecutar
from .seguridad import rol_requerido, usuario_actual

bp = Blueprint("consultas", __name__, url_prefix="/api/consultas")

# Colombia no tiene horario de verano: UTC-5 fijo. El contenedor corre en UTC, y el
# navegador envía la hora local del usuario.
HORA_LOCAL = timezone(timedelta(hours=-5), "America/Bogota")

MINUTOS_POR_TURNO = 30
HORA_APERTURA = 7       # primer turno: 07:00
HORA_CIERRE = 19        # último turno: 18:30
DIAS_MAX_ANTICIPACION = 90
MAX_DIAGNOSTICO = 255
MAX_NOTAS = 5000
TIPOS_CONSENTIMIENTO = ("metricas", "alertas")
DIAS_METRICAS_POR_DEFECTO = 30
MAX_FILAS_METRICAS = 500


# ================================================================== Utilidades
def _ahora() -> datetime:
    """Hora local de Colombia, sin zona (así se guarda fecha_hora en la base)."""
    return datetime.now(HORA_LOCAL).replace(tzinfo=None)


def _formato(fecha) -> str | None:
    return fecha.strftime("%Y-%m-%dT%H:%M") if fecha else None


def _datos_json() -> dict:
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        abort(400, description="El cuerpo debe ser un objeto JSON.")
    return datos


def _entero_positivo(valor, campo: str) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int) or valor <= 0:
        abort(400, description=f"{campo} debe ser un entero positivo.")
    return valor


def _texto(valor, campo: str, maximo: int, obligatorio: bool = False) -> str | None:
    if valor is None:
        valor = ""
    if not isinstance(valor, str):
        abort(400, description=f"{campo} debe ser texto.")
    valor = valor.strip()
    if obligatorio and not valor:
        abort(400, description=f"{campo} es obligatorio.")
    if len(valor) > maximo:
        abort(400, description=f"{campo} admite máximo {maximo} caracteres.")
    return valor or None


def _validar_fecha_hora(valor) -> datetime:
    """Acepta 'AAAA-MM-DDTHH:MM' (lo que envía un input datetime-local)."""
    if not isinstance(valor, str):
        abort(400, description="La fecha y hora deben tener el formato AAAA-MM-DDTHH:MM.")
    try:
        fecha = datetime.strptime(valor.strip()[:16], "%Y-%m-%dT%H:%M")
    except ValueError:
        abort(400, description="La fecha y hora deben tener el formato AAAA-MM-DDTHH:MM.")
    ahora = _ahora()
    if fecha <= ahora:
        abort(400, description="La cita debe ser en una fecha y hora futuras.")
    if fecha > ahora + timedelta(days=DIAS_MAX_ANTICIPACION):
        abort(400, description=f"Solo se pueden agendar citas con hasta {DIAS_MAX_ANTICIPACION} días de anticipación.")
    if fecha.minute % MINUTOS_POR_TURNO != 0:
        abort(400, description=f"Las citas se agendan en turnos de {MINUTOS_POR_TURNO} minutos (hh:00 o hh:30).")
    if not HORA_APERTURA <= fecha.hour < HORA_CIERRE:
        abort(400, description=f"El horario de atención es de {HORA_APERTURA}:00 a {HORA_CIERRE}:00.")
    return fecha


def _error_bd(mensaje: str):
    """Revierte la transacción, registra el detalle y devuelve un mensaje genérico."""
    current_app.logger.exception("Error de base de datos en el módulo de consultas")
    try:
        conexion().rollback()
    except mysql.connector.Error:
        current_app.logger.exception("No fue posible revertir la transacción de consultas")
    return jsonify(error=mensaje), 500


def _profesional_activo(profesional_id: int) -> dict:
    profesional = consultar(
        "SELECT c.id, c.nombre, c.email, p.especialidad, p.costo_consulta "
        "FROM cuentas c JOIN perfiles_profesionales p ON p.cuenta_id = c.id "
        "WHERE c.id = %s AND c.rol = 'profesional' AND c.estado = 'activo'",
        (profesional_id,),
        uno=True,
    )
    if not profesional:
        abort(404, description="El profesional no existe o no está disponible.")
    return profesional


def _consulta_del_usuario(consulta_id: int, usuario: dict, bloquear: bool = False) -> dict:
    """Devuelve la consulta solo si el usuario participa en ella; si no, 404."""
    columna = "paciente_id" if usuario["rol"] == "paciente" else "profesional_id"
    consulta = consultar(
        "SELECT id, paciente_id, profesional_id, fecha_hora, estado, costo_creditos, "
        "diagnostico_resumido, notas_clinicas, creado_en "
        f"FROM consultas WHERE id = %s AND {columna} = %s" + (" FOR UPDATE" if bloquear else ""),
        (consulta_id, usuario["id"]),
        uno=True,
    )
    if not consulta:
        abort(404, description="Consulta no encontrada.")
    return consulta


def _serializar(fila: dict) -> dict:
    return {
        "id": fila["id"],
        "fecha_hora": _formato(fila["fecha_hora"]),
        "estado": fila["estado"],
        "costo_creditos": fila["costo_creditos"],
        "diagnostico_resumido": fila.get("diagnostico_resumido"),
        "notas_clinicas": fila.get("notas_clinicas"),
        "paciente": {"id": fila["paciente_id"], "nombre": fila.get("paciente_nombre")},
        "profesional": {
            "id": fila["profesional_id"],
            "nombre": fila.get("profesional_nombre"),
            "especialidad": fila.get("especialidad"),
        },
        "cancelable": fila["estado"] == "agendada" and fila["fecha_hora"] > _ahora(),
    }


def _saldo(cuenta_id: int) -> int:
    fila = consultar("SELECT creditos FROM cuentas WHERE id = %s", (cuenta_id,), uno=True)
    return int(fila["creditos"]) if fila else 0


def _cobrar(paciente_id: int, costo: int, consulta_id: int) -> None:
    """Descuenta créditos y deja el movimiento en el libro. Debe llamarse dentro de la
    transacción, después de bloquear la fila de la cuenta con SELECT ... FOR UPDATE.

    Sigue la misma convención del módulo de créditos (Carlos): monto negativo = salida.
    Si se integra la función descontar_creditos de rutas_creditos.py, puede reemplazar
    a esta sin cambiar las rutas.
    """
    ejecutar("UPDATE cuentas SET creditos = creditos - %s WHERE id = %s", (costo, paciente_id))
    ejecutar(
        "INSERT INTO movimientos_credito (cuenta_id, tipo, monto, referencia) VALUES (%s, 'consulta', %s, %s)",
        (paciente_id, -costo, f"consulta:{consulta_id}"),
    )


def _reembolsar(paciente_id: int, costo: int, consulta_id: int) -> None:
    ejecutar("UPDATE cuentas SET creditos = creditos + %s WHERE id = %s", (costo, paciente_id))
    ejecutar(
        "INSERT INTO movimientos_credito (cuenta_id, tipo, monto, referencia) VALUES (%s, 'consulta', %s, %s)",
        (paciente_id, costo, f"consulta:{consulta_id}:reembolso"),
    )


# ================================================================ Profesionales
@bp.get("/profesionales")
@rol_requerido("paciente", "profesional")
def listar_profesionales():
    """Profesionales activos con especialidad y costo, para agendar."""
    filas = consultar(
        "SELECT c.id, c.nombre, p.especialidad, p.costo_consulta "
        "FROM cuentas c JOIN perfiles_profesionales p ON p.cuenta_id = c.id "
        "WHERE c.rol = 'profesional' AND c.estado = 'activo' ORDER BY c.nombre"
    )
    return jsonify(profesionales=filas)


@bp.get("/horarios-ocupados")
@rol_requerido("paciente", "profesional")
def horarios_ocupados():
    """Turnos no disponibles de un profesional en un día (incluye los cancelados, que no se
    reutilizan). No revela quién los tomó."""
    try:
        profesional_id = int(request.args.get("profesional_id", ""))
        dia = datetime.strptime(request.args.get("fecha", ""), "%Y-%m-%d")
    except ValueError:
        abort(400, description="Indique profesional_id y fecha (AAAA-MM-DD).")
    filas = consultar(
        "SELECT fecha_hora FROM consultas WHERE profesional_id = %s "
        "AND fecha_hora >= %s AND fecha_hora < %s ORDER BY fecha_hora",
        (profesional_id, dia, dia + timedelta(days=1)),
    )
    return jsonify(ocupados=[_formato(f["fecha_hora"]) for f in filas])


# ==================================================================== Historial
@bp.get("")
@rol_requerido("paciente", "profesional")
def historial():
    """Cada usuario ve solo sus citas: el paciente las suyas y el profesional las que atiende."""
    usuario = usuario_actual()
    columna = "c.paciente_id" if usuario["rol"] == "paciente" else "c.profesional_id"
    filas = consultar(
        "SELECT c.id, c.paciente_id, c.profesional_id, c.fecha_hora, c.estado, c.costo_creditos, "
        "c.diagnostico_resumido, c.notas_clinicas, pa.nombre AS paciente_nombre, "
        "pr.nombre AS profesional_nombre, pp.especialidad "
        "FROM consultas c "
        "JOIN cuentas pa ON pa.id = c.paciente_id "
        "JOIN cuentas pr ON pr.id = c.profesional_id "
        "LEFT JOIN perfiles_profesionales pp ON pp.cuenta_id = c.profesional_id "
        f"WHERE {columna} = %s ORDER BY c.fecha_hora DESC",
        (usuario["id"],),
    )
    return jsonify(
        rol=usuario["rol"],
        saldo=_saldo(usuario["id"]),
        consultas=[_serializar(f) for f in filas],
    )


# ======================================================================= Agenda
@bp.post("")
@rol_requerido("paciente")
def agendar():
    """El paciente agenda y confirma la cita; el costo se descuenta en ese momento."""
    paciente = usuario_actual()
    datos = _datos_json()
    profesional_id = _entero_positivo(datos.get("profesional_id"), "profesional_id")
    fecha_hora = _validar_fecha_hora(datos.get("fecha_hora"))
    profesional = _profesional_activo(profesional_id)
    costo = int(profesional["costo_consulta"])  # lo fija el servidor, nunca el cliente

    try:
        # Bloquea la cuenta del paciente hasta el commit: evita el doble gasto.
        cuenta = consultar(
            "SELECT creditos, email, nombre FROM cuentas WHERE id = %s AND estado = 'activo' FOR UPDATE",
            (paciente["id"],),
            uno=True,
        )
        if not cuenta:
            conexion().rollback()
            abort(403, description="Su cuenta no está activa.")
        if consultar(
            "SELECT 1 AS ocupado FROM consultas WHERE paciente_id = %s AND fecha_hora = %s AND estado <> 'cancelada'",
            (paciente["id"], fecha_hora),
            uno=True,
        ):
            conexion().rollback()
            return jsonify(error="Ya tiene otra cita agendada en ese mismo horario."), 409
        if cuenta["creditos"] < costo:
            conexion().rollback()
            return jsonify(error=f"Saldo insuficiente: la consulta cuesta {costo} créditos y tiene {cuenta['creditos']}."), 409

        # Las consultas canceladas se conservan (historial y trazabilidad del reembolso), así que
        # la restricción única deja ese turno bloqueado; el INSERT falla con 1062 y se informa.
        consulta_id = ejecutar(
            "INSERT INTO consultas (paciente_id, profesional_id, fecha_hora, estado, costo_creditos) "
            "VALUES (%s, %s, %s, 'agendada', %s)",
            (paciente["id"], profesional_id, fecha_hora, costo),
        )
        _cobrar(paciente["id"], costo, consulta_id)
        confirmar()
    except mysql.connector.IntegrityError as error:
        conexion().rollback()
        if error.errno == 1062:
            return jsonify(error="Ese horario ya fue reservado. Elija otro."), 409
        return _error_bd("No fue posible agendar la consulta.")
    except mysql.connector.Error:
        return _error_bd("No fue posible agendar la consulta.")

    # Correos sin datos clínicos: solo lo necesario para la cita.
    cuando = fecha_hora.strftime("%Y-%m-%d %H:%M")
    correo.enviar(
        cuenta["email"],
        "Consulta confirmada",
        f"Hola {cuenta['nombre']}. Su consulta con {profesional['nombre']} quedó confirmada para el {cuando}. "
        f"Se descontaron {costo} créditos de su saldo.",
    )
    correo.enviar(
        profesional["email"],
        "Nueva consulta agendada",
        f"Hola {profesional['nombre']}. Tiene una nueva consulta agendada para el {cuando}.",
    )
    return jsonify(
        mensaje=f"Consulta confirmada para el {cuando}. Se descontaron {costo} créditos.",
        consulta_id=consulta_id,
        saldo=cuenta["creditos"] - costo,
    ), 201


@bp.post("/<int:consulta_id>/cancelar")
@rol_requerido("paciente", "profesional")
def cancelar(consulta_id):
    """Cancela una cita agendada y devuelve los créditos al paciente."""
    usuario = usuario_actual()
    try:
        consulta = _consulta_del_usuario(consulta_id, usuario, bloquear=True)
        if consulta["estado"] != "agendada":
            conexion().rollback()
            return jsonify(error="Solo se pueden cancelar consultas agendadas."), 409
        if usuario["rol"] == "paciente" and consulta["fecha_hora"] <= _ahora():
            conexion().rollback()
            return jsonify(error="La consulta ya comenzó; no se puede cancelar."), 409
        ejecutar("UPDATE consultas SET estado = 'cancelada' WHERE id = %s", (consulta_id,))
        _reembolsar(consulta["paciente_id"], consulta["costo_creditos"], consulta_id)
        confirmar()
    except mysql.connector.Error:
        return _error_bd("No fue posible cancelar la consulta.")
    return jsonify(mensaje=f"Consulta cancelada. Se devolvieron {consulta['costo_creditos']} créditos al paciente.")


# ============================================================== Notas clínicas
@bp.put("/<int:consulta_id>/notas")
@rol_requerido("profesional")
def registrar_notas(consulta_id):
    """Solo el profesional de la consulta registra diagnóstico y notas; la marca como realizada."""
    profesional = usuario_actual()
    datos = _datos_json()
    diagnostico = _texto(datos.get("diagnostico_resumido"), "El diagnóstico resumido", MAX_DIAGNOSTICO, obligatorio=True)
    notas = _texto(datos.get("notas_clinicas"), "Las notas clínicas", MAX_NOTAS)
    try:
        consulta = _consulta_del_usuario(consulta_id, profesional, bloquear=True)
        if consulta["estado"] == "cancelada":
            conexion().rollback()
            return jsonify(error="No se pueden registrar notas en una consulta cancelada."), 409
        if consulta["fecha_hora"] > _ahora():
            conexion().rollback()
            return jsonify(error="La consulta aún no ha comenzado; registre las notas durante o después de la cita."), 409
        ejecutar(
            "UPDATE consultas SET diagnostico_resumido = %s, notas_clinicas = %s, estado = 'realizada' WHERE id = %s",
            (diagnostico, notas, consulta_id),
        )
        confirmar()
    except mysql.connector.Error:
        return _error_bd("No fue posible guardar las notas clínicas.")
    return jsonify(mensaje="Notas clínicas guardadas. La consulta quedó como realizada.")


# ============================================================ Consentimientos
@bp.get("/consentimientos")
@rol_requerido("paciente", "profesional")
def listar_consentimientos():
    """Paciente: profesionales con los que tiene consultas y qué les autorizó.
    Profesional: pacientes que le otorgaron consentimiento."""
    usuario = usuario_actual()
    if usuario["rol"] == "paciente":
        filas = consultar(
            "SELECT pr.id AS profesional_id, pr.nombre AS profesional_nombre, "
            "MAX(CASE WHEN co.tipo = 'metricas' AND co.otorgado = 1 THEN 1 ELSE 0 END) AS metricas, "
            "MAX(CASE WHEN co.tipo = 'alertas' AND co.otorgado = 1 THEN 1 ELSE 0 END) AS alertas "
            "FROM (SELECT DISTINCT profesional_id FROM consultas WHERE paciente_id = %s AND estado <> 'cancelada') v "
            "JOIN cuentas pr ON pr.id = v.profesional_id "
            "LEFT JOIN consentimientos co ON co.profesional_id = v.profesional_id AND co.paciente_id = %s "
            "GROUP BY pr.id, pr.nombre ORDER BY pr.nombre",
            (usuario["id"], usuario["id"]),
        )
        return jsonify(consentimientos=[
            {"profesional_id": f["profesional_id"], "profesional_nombre": f["profesional_nombre"],
             "metricas": bool(f["metricas"]), "alertas": bool(f["alertas"])}
            for f in filas
        ])
    filas = consultar(
        "SELECT pa.id AS paciente_id, pa.nombre AS paciente_nombre, co.tipo "
        "FROM consentimientos co JOIN cuentas pa ON pa.id = co.paciente_id "
        "WHERE co.profesional_id = %s AND co.otorgado = 1 ORDER BY pa.nombre",
        (usuario["id"],),
    )
    return jsonify(consentimientos=filas)


@bp.put("/consentimientos")
@rol_requerido("paciente")
def actualizar_consentimiento():
    """El paciente otorga o revoca a un profesional el acceso a sus métricas o a sus alertas.
    Solo puede hacerlo con profesionales con los que tiene o tuvo una consulta."""
    paciente = usuario_actual()
    datos = _datos_json()
    profesional_id = _entero_positivo(datos.get("profesional_id"), "profesional_id")
    tipo = datos.get("tipo")
    if tipo not in TIPOS_CONSENTIMIENTO:
        abort(400, description="El tipo de consentimiento debe ser 'metricas' o 'alertas'.")
    otorgado = datos.get("otorgado")
    if not isinstance(otorgado, bool):
        abort(400, description="otorgado debe ser verdadero o falso.")
    if not consultar(
        "SELECT 1 AS vinculo FROM consultas WHERE paciente_id = %s AND profesional_id = %s AND estado <> 'cancelada' LIMIT 1",
        (paciente["id"], profesional_id),
        uno=True,
    ):
        abort(404, description="Solo puede autorizar a profesionales con los que tiene una consulta.")
    try:
        ejecutar(
            "INSERT INTO consentimientos (paciente_id, profesional_id, tipo, otorgado) VALUES (%s, %s, %s, %s) "
            "ON DUPLICATE KEY UPDATE otorgado = VALUES(otorgado)",
            (paciente["id"], profesional_id, tipo, int(otorgado)),
        )
        confirmar()
    except mysql.connector.Error:
        return _error_bd("No fue posible actualizar el consentimiento.")
    accion = "otorgado" if otorgado else "revocado"
    return jsonify(mensaje=f"Consentimiento de {tipo} {accion}.")


# ===================================================== Métricas del paciente
@bp.get("/<int:consulta_id>/metricas")
@rol_requerido("profesional")
def metricas_del_paciente(consulta_id):
    """El profesional ve el historial del wearable del paciente de SU consulta, solo con
    consentimiento 'metricas' vigente. Sin consentimiento responde 403."""
    profesional = usuario_actual()
    consulta = _consulta_del_usuario(consulta_id, profesional)
    if consulta["estado"] == "cancelada":
        abort(409, description="La consulta está cancelada.")
    if not consultar(
        "SELECT 1 AS permitido FROM consentimientos "
        "WHERE paciente_id = %s AND profesional_id = %s AND tipo = 'metricas' AND otorgado = 1",
        (consulta["paciente_id"], profesional["id"]),
        uno=True,
    ):
        abort(403, description="El paciente no ha autorizado el acceso a sus métricas.")
    try:
        dias = min(max(int(request.args.get("dias", DIAS_METRICAS_POR_DEFECTO)), 1), 365)
    except ValueError:
        abort(400, description="dias debe ser un número entero.")
    filas = consultar(
        "SELECT tipo, valor, unidad, medido_en FROM metricas "
        "WHERE paciente_id = %s AND medido_en >= %s ORDER BY medido_en DESC LIMIT %s",
        (consulta["paciente_id"], _ahora() - timedelta(days=dias), MAX_FILAS_METRICAS),
    )
    return jsonify(
        dias=dias,
        metricas=[
            {"tipo": f["tipo"], "valor": float(f["valor"]), "unidad": f["unidad"], "medido_en": _formato(f["medido_en"])}
            for f in filas
        ],
    )
