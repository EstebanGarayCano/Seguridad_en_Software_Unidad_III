"""Rutas de soporte: salud, configuración, directorio, perfil y API externa de ejemplo."""
from flask import Blueprint, abort, current_app, jsonify, request, session

from . import api_externa
from . import registro_servicio as reg
from .db import confirmar, consultar, ejecutar
from .seguridad import login_requerido

bp = Blueprint("general", __name__, url_prefix="/api")


@bp.get("/salud")
def salud():
    consultar("SELECT 1 AS ok", uno=True)
    return jsonify(estado="ok")


@bp.get("/config")
def config_publica():
    caso = current_app.config["CASO"]
    return jsonify(
        caso=caso["clave"],
        nombre=caso["nombre"],
        roles=caso["roles"],
        api_externa=current_app.config["EXTERNAL_API_BASE_URL"],
    )


# ----------------------------------------------------------------- Directorio
@bp.get("/directorio")
def directorio():
    """Busca profesionales activos por nombre o especialidad (público).

    Antes concatenaba el término en el SQL (inyección SQL) y listaba también pacientes y
    administradores. Ahora va parametrizado y solo expone profesionales activos (Alejandro).
    """
    termino = str(request.args.get("q", "")).strip()[:80]
    patron = "%" + termino.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    resultados = consultar(
        "SELECT c.id, c.nombre, c.rol, p.especialidad, p.costo_consulta "
        "FROM cuentas c JOIN perfiles_profesionales p ON p.cuenta_id = c.id "
        "WHERE c.estado = 'activo' AND c.rol = 'profesional' "
        "AND (c.nombre LIKE %s OR p.especialidad LIKE %s) ORDER BY c.nombre LIMIT 100",
        (patron, patron),
    )
    return jsonify(resultados=resultados)


# --------------------------------------------------------------------- Perfil
@bp.get("/cuentas/<int:id_cuenta>")
@login_requerido
def ver_cuenta(id_cuenta):
    if id_cuenta != session.get("id_cuenta"):
        abort(404)
    cuenta = consultar("SELECT * FROM cuentas WHERE id = %s", (id_cuenta,), uno=True)
    if not cuenta:
        abort(404)
    return jsonify(cuenta=reg.serializar(cuenta))


@bp.put("/cuentas/<int:id_cuenta>")
@login_requerido
def actualizar_cuenta(id_cuenta):
    if id_cuenta != session.get("id_cuenta"):
        abort(404)
    datos = request.get_json(silent=True) or {}
    if set(datos) != {"nombre"}:
        abort(400, description="Solo se puede actualizar el nombre del perfil.")
    nombre = reg.validar_nombre(datos.get("nombre"))
    if not nombre:
        abort(400, description="No hay datos para actualizar.")
    ejecutar("UPDATE cuentas SET nombre = %s WHERE id = %s", (nombre, id_cuenta))
    confirmar()
    cuenta = consultar("SELECT * FROM cuentas WHERE id = %s", (id_cuenta,), uno=True)
    return jsonify(cuenta=reg.serializar(cuenta))


# ---------------------------------------------------------------- API externa
@bp.get("/ejemplo/api-externa")
@login_requerido
def ejemplo_api_externa():
    """Consulta únicamente una ruta construida a partir de la configuración del servidor."""
    caso = current_app.config["CASO"]["clave"]
    try:
        if caso == "healthsync":
            respuesta = api_externa.get(
                api_externa.url("dataPoints"),
                params={"schema": "heart-rate", "usuario": session["id_cuenta"], "dias": 1},
            )
            return jsonify(fuente="Open mHealth (simulada)", muestras=respuesta.json()[:5])
        respuesta = api_externa.post(
            api_externa.url("chat/completions"),
            {"model": "simulado/eco-1", "messages": [{"role": "user", "content": "Hola desde la plantilla"}]},
        )
        return jsonify(fuente="OpenRouter (simulada)", respuesta=respuesta.json()["choices"][0]["message"]["content"])
    except api_externa.ErrorApiExterna as error:
        return jsonify(error=f"La API externa no respondió: {error}"), 502
