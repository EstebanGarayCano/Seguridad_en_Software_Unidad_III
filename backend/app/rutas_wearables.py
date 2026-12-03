"""Vinculación de wearables de los pacientes de HealthSync."""
from flask import Blueprint, abort, jsonify, request

from .db import confirmar, consultar, ejecutar
from .seguridad import rol_requerido, usuario_actual

bp = Blueprint("wearables", __name__, url_prefix="/api/wearables")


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
    if request.headers.get("Sec-Fetch-Site") in {"same-site", "cross-site"}:
        abort(403, description="La vinculación debe iniciarse desde HealthSync.")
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
