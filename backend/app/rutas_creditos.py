"""Saldo, movimientos y transferencias de créditos enteros de HealthSync."""
from uuid import UUID

from flask import Blueprint, abort, current_app, jsonify, request
from mysql.connector import Error as ErrorMySQL

from .db import confirmar, conexion, consultar, ejecutar
from .seguridad import login_requerido, usuario_actual

bp = Blueprint("creditos", __name__, url_prefix="/api/creditos")
MAX_CREDITOS = 2**63 - 1
POR_PAGINA = 25


@bp.before_request
def exigir_mismo_origen():
    sitio = request.headers.get("Sec-Fetch-Site")
    origen = request.headers.get("Origin")
    if sitio in {"same-site", "cross-site"} or (
        not sitio and origen and origen != request.host_url.rstrip("/")
    ):
        abort(403, description="Accede a los créditos desde HealthSync.")


@bp.errorhandler(ErrorMySQL)
def error_base(error):
    current_app.logger.warning("Error de MySQL en créditos (%s)", error.errno)
    return jsonify(error="No se pudo completar la operación. Revisa tus movimientos."), 503


def _monto(valor):
    # Vue envía texto decimal para conservar la precisión de BIGINT.
    if isinstance(valor, str) and valor.isascii() and valor.isdecimal() and len(valor) <= 19:
        valor = int(valor)
    if type(valor) is not int or not 1 <= valor <= MAX_CREDITOS:
        abort(400, description="El monto debe ser un número entero positivo dentro del rango permitido.")
    return valor


def _cuenta(cuenta_id, bloquear=False):
    sql = "SELECT id, email, estado, creditos FROM cuentas WHERE id = %s"
    if bloquear:
        sql += " FOR UPDATE"
    cuenta = consultar(sql, (cuenta_id,), uno=True)
    if not cuenta or cuenta["estado"] != "activo":
        abort(403, description="La operación requiere cuentas activas.")
    return cuenta


def _movimiento(cuenta_id, tipo, monto, referencia):
    ejecutar(
        "INSERT INTO movimientos_credito (cuenta_id, tipo, monto, referencia) VALUES (%s, %s, %s, %s)",
        (cuenta_id, tipo, monto, referencia),
    )


def _debitar(cuenta, monto):
    if cuenta["creditos"] < monto:
        abort(409, description="El saldo es insuficiente.")
    ejecutar("UPDATE cuentas SET creditos = creditos - %s WHERE id = %s", (monto, cuenta["id"]))


def descontar_creditos(cuenta_id, monto, referencia):
    """Cobra una consulta una vez por cuenta y referencia. El llamador confirma o revierte
    la cita y el cobro juntos, sobre la conexión de app.db en el mismo contexto Flask.
    """
    monto = _monto(monto)
    if type(referencia) not in (int, str) or not 1 <= len(str(referencia).strip()) <= 80:
        abort(400, description="Se requiere la referencia de la consulta.")
    referencia = str(referencia).strip()
    cuenta = _cuenta(cuenta_id, bloquear=True)
    previo = consultar(
        "SELECT monto FROM movimientos_credito WHERE cuenta_id = %s AND tipo = 'consulta' "
        "AND referencia = %s LIMIT 1 FOR UPDATE", (cuenta_id, referencia), uno=True,
    )
    if previo:
        if previo["monto"] != -monto:
            abort(409, description="La consulta ya tiene un cobro por otro monto.")
        return
    _debitar(cuenta, monto)
    _movimiento(cuenta_id, "consulta", -monto, referencia)


@bp.get("/saldo")
@login_requerido
def saldo():
    return jsonify(saldo=str(_cuenta(usuario_actual()["id"])["creditos"]))


@bp.get("/movimientos")
@login_requerido
def movimientos():
    cuenta = _cuenta(usuario_actual()["id"])
    antes = request.args.get("antes")
    sql = "SELECT id, tipo, monto, referencia, creado_en FROM movimientos_credito WHERE cuenta_id = %s"
    params = [cuenta["id"]]
    if antes is not None:
        if not antes.isascii() or not antes.isdecimal() or len(antes) > 20 or not 1 <= int(antes) < 2**64:
            abort(400, description="El cursor del historial es inválido.")
        sql += " AND id < %s"
        params.append(int(antes))
    filas = consultar(sql + " ORDER BY id DESC LIMIT %s", (*params, POR_PAGINA + 1))
    pagina = filas[:POR_PAGINA]
    for fila in pagina:
        fila["monto"] = str(fila["monto"])
        fila["id"] = str(fila["id"])
        fila["creado_en"] = fila["creado_en"].isoformat(sep=" ")
        if fila["tipo"] in ("transferencia_enviada", "transferencia_recibida") and fila["referencia"]:
            fila["referencia"] = fila["referencia"].split(":")[-1]
    siguiente = pagina[-1]["id"] if len(filas) > POR_PAGINA else None
    return jsonify(movimientos=pagina, siguiente=siguiente)


def _transferir(origen_id, email, monto, clave):
    destino = consultar("SELECT id FROM cuentas WHERE email = %s", (email,), uno=True)
    if not destino:
        abort(404, description="No se encontró la cuenta de destino.")
    destino_id = destino["id"]
    if origen_id == destino_id:
        abort(400, description="Elige una cuenta distinta a la tuya.")

    # Adquirir cada bloqueo por clave primaria en el mismo orden en ambos sentidos.
    cuentas = {i: _cuenta(i, bloquear=True) for i in sorted((origen_id, destino_id))}
    if cuentas[destino_id]["email"].lower() != email:
        abort(409, description="La cuenta de destino cambió. Verifica el correo.")
    previo = consultar(
        "SELECT referencia FROM movimientos_credito WHERE cuenta_id = %s "
        "AND tipo = 'transferencia_enviada' AND referencia LIKE %s LIMIT 1",
        (origen_id, clave + ":%"), uno=True,
    )
    if previo:
        transferencia_id = previo["referencia"].split(":")[1]
        anterior = consultar(
            "SELECT destino_id, monto FROM transferencias WHERE id = %s AND origen_id = %s",
            (transferencia_id, origen_id), uno=True,
        )
        if not anterior or anterior["destino_id"] != destino_id or anterior["monto"] != monto:
            abort(409, description="La operación ya se utilizó con otros datos.")
        return transferencia_id, 200

    if cuentas[destino_id]["creditos"] > MAX_CREDITOS - monto:
        abort(409, description="El saldo de destino superaría el máximo permitido.")
    _debitar(cuentas[origen_id], monto)
    ejecutar("UPDATE cuentas SET creditos = creditos + %s WHERE id = %s", (monto, destino_id))
    transferencia_id = ejecutar(
        "INSERT INTO transferencias (origen_id, destino_id, monto) VALUES (%s, %s, %s)",
        (origen_id, destino_id, monto),
    )
    referencia = f"{clave}:{transferencia_id}"
    _movimiento(origen_id, "transferencia_enviada", -monto, referencia)
    _movimiento(destino_id, "transferencia_recibida", monto, referencia)
    return str(transferencia_id), 201


@bp.post("/transferencias")
@login_requerido
def transferir():
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict) or datos.keys() != {"destino", "monto", "operacion"}:
        abort(400, description="Envía destinatario, monto e identificador de operación.")
    email = datos["destino"]
    if not isinstance(email, str) or not 1 <= len(email.strip()) <= 254:
        abort(400, description="Indica el correo del destinatario.")
    monto = _monto(datos["monto"])
    try:
        clave = UUID(str(datos["operacion"])).hex
    except ValueError:
        abort(400, description="Identificador de operación inválido.")
    try:
        # Tras esperar el bloqueo, un reintento debe ver el movimiento ya confirmado.
        conexion().start_transaction(isolation_level="READ COMMITTED")
        numero, estado = _transferir(usuario_actual()["id"], email.strip().lower(), monto, clave)
        confirmar()
    except Exception:
        conexion().rollback()
        raise
    return jsonify(transferencia=numero), estado
