"""Dispositivos vinculados y métricas del perfil de cada paciente."""
from datetime import datetime, timezone
from decimal import Decimal

from flask import Blueprint, abort, jsonify, request
from mysql.connector import Error as ErrorMySQL

from . import api_externa
from .db import confirmar, conexion, consultar, ejecutar
from .seguridad import rol_requerido, usuario_actual

bp = Blueprint("wearables", __name__, url_prefix="/api/wearables")

# Campo, unidad y número máximo de lecturas diarias del simulador.
METRICAS = {
    "heart-rate": ("heart_rate", "beats/min", 24),
    "step-count": ("step_count", "steps", 1),
    "oxygen-saturation": ("oxygen_saturation", "%", 24),
    "sleep-duration": ("sleep_duration", "h", 1),
}
POR_PAGINA = 25


@bp.before_request
def exigir_mismo_origen():
    sitio = request.headers.get("Sec-Fetch-Site")
    origen = request.headers.get("Origin")
    if sitio in {"same-site", "cross-site"} or (
        not sitio and origen and origen != request.host_url.rstrip("/")
    ):
        abort(403, description="Accede a los wearables desde HealthSync.")


@bp.get("/dispositivos")
@rol_requerido("paciente")
def listar_dispositivos():
    filas = consultar(
        "SELECT id, nombre, tipo FROM dispositivos "
        "WHERE paciente_id = %s ORDER BY vinculado_en DESC, id DESC",
        (usuario_actual()["id"],),
    )
    return jsonify(dispositivos=filas)


def _texto(datos, campo, limite):
    valor = datos[campo]
    if not isinstance(valor, str) or not 1 <= len(valor.strip()) <= limite:
        abort(400, description=f"El campo {campo} debe tener entre 1 y {limite} caracteres.")
    return valor.strip()


@bp.post("/dispositivos")
@rol_requerido("paciente")
def vincular_dispositivo():
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict) or datos.keys() != {"nombre", "tipo"}:
        abort(400, description="Envía el nombre y el tipo del dispositivo.")

    nombre = _texto(datos, "nombre", 80)
    tipo = _texto(datos, "tipo", 40)
    dispositivo_id = ejecutar(
        "INSERT INTO dispositivos (paciente_id, nombre, tipo) VALUES (%s, %s, %s)",
        (usuario_actual()["id"], nombre, tipo),
    )
    confirmar()
    return jsonify(dispositivo={"id": dispositivo_id, "nombre": nombre, "tipo": tipo}), 201


def _lecturas(paciente, tipo, dias):
    campo, unidad, por_dia = METRICAS[tipo]
    respuesta = api_externa.get(api_externa.url("dataPoints"), params={
        "schema": tipo, "usuario": str(paciente), "dias": dias,
    })
    if respuesta.status_code != 200:
        raise ValueError("Estado HTTP inesperado")
    puntos = respuesta.json()
    if not isinstance(puntos, list) or len(puntos) > dias * por_dia:
        raise ValueError("Serie inválida")
    filas = []
    for punto in puntos:
        esquema = punto["header"]["schema_id"]
        cuerpo = punto["body"]
        dato = cuerpo[campo]
        if esquema["namespace"] != "omh" or esquema["name"] != tipo or dato["unit"] != unidad:
            raise ValueError("Esquema o unidad inesperados")
        if type(dato["value"]) not in (int, float):
            raise ValueError("Valor no numérico")
        valor = Decimal(str(dato["value"]))
        if not valor.is_finite() or not 0 <= valor <= Decimal("99999999.99") or valor != round(valor, 2):
            raise ValueError("Valor fuera del rango de almacenamiento")
        if (tipo == "step-count" and valor != int(valor)) or (
            tipo == "oxygen-saturation" and valor > 100
        ) or (tipo == "sleep-duration" and valor > 24):
            raise ValueError("Valor incompatible con la métrica")
        hora = datetime.fromisoformat(cuerpo["effective_time_frame"]["date_time"])
        if hora.tzinfo is None:
            raise ValueError("Falta la zona horaria")
        utc = hora.astimezone(timezone.utc).replace(tzinfo=None)
        if utc.year < 1000 or utc.microsecond:
            raise ValueError("Fecha fuera del formato admitido")
        filas.append((paciente, tipo, valor, unidad, utc))
    return filas


@bp.post("/sincronizar")
@rol_requerido("paciente")
def sincronizar():
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict) or datos.keys() != {"dias"}:
        abort(400, description="Indica el número de días que deseas sincronizar.")
    dias = datos["dias"]
    if type(dias) is not int or not 1 <= dias <= 30:
        abort(400, description="El período debe ser de 1 a 30 días.")
    paciente = usuario_actual()["id"]
    if not consultar("SELECT id FROM dispositivos WHERE paciente_id = %s LIMIT 1", (paciente,), uno=True):
        abort(409, description="Vincula un dispositivo antes de sincronizar.")
    conexion().rollback()  # Finaliza la lectura antes de esperar a la API.
    filas = []
    try:
        for tipo in METRICAS:
            filas.extend(_lecturas(paciente, tipo, dias))
    except (api_externa.ErrorApiExterna, ValueError, KeyError, TypeError, OverflowError):
        abort(502, description="No se pudo completar la lectura del simulador. Inténtalo de nuevo.")

    # La clave única (paciente_id, tipo, medido_en) conserva la primera lectura.
    try:
        with conexion().cursor() as cursor:
            cursor.executemany(
                "INSERT INTO metricas (paciente_id, tipo, valor, unidad, medido_en) "
                "VALUES (%s, %s, %s, %s, %s) ON DUPLICATE KEY UPDATE id = metricas.id",
                filas,
            )
            nuevas = cursor.rowcount if filas else 0
        confirmar()
    except ErrorMySQL:
        conexion().rollback()
        abort(503, description="No se pudo guardar la sincronización. Inténtalo de nuevo.")
    return jsonify(recibidas=len(filas), nuevas=nuevas)


@bp.get("/metricas")
@rol_requerido("paciente")
def historial():
    paciente = usuario_actual()["id"]
    tipo = request.args.get("tipo")
    antes = request.args.get("antes")
    sql = "SELECT id, tipo, valor, unidad, medido_en FROM metricas WHERE paciente_id = %s"
    params = [paciente]
    if tipo is not None:
        if tipo not in METRICAS:
            abort(400, description="Tipo de métrica desconocido.")
        sql += " AND tipo = %s"
        params.append(tipo)
    if antes is not None:
        if not antes.isascii() or not antes.isdecimal() or len(antes) > 20 or not 0 < int(antes) < 2**64:
            abort(400, description="Página inválida.")
        ancla = consultar("SELECT medido_en FROM metricas WHERE id = %s AND paciente_id = %s",
                         (int(antes), paciente), uno=True)
        if not ancla:
            abort(400, description="Página inválida.")
        sql += " AND (medido_en, id) < (%s, %s)"
        params.extend((ancla["medido_en"], int(antes)))
    filas = consultar(sql + " ORDER BY medido_en DESC, id DESC LIMIT %s", (*params, POR_PAGINA + 1))
    pagina = filas[:POR_PAGINA]
    for fila in pagina:
        fila["id"] = str(fila["id"])
        fila["medido_en"] = fila["medido_en"].replace(tzinfo=timezone.utc).isoformat()
    siguiente = pagina[-1]["id"] if len(filas) > POR_PAGINA else None
    return jsonify(metricas=pagina, siguiente=siguiente)
