"""Registro y verificación: panel de administración, referidos y puntos, robot de validación.
Responsable: Esteban.

El alta de cuentas (con fecha de nacimiento y tarjeta profesional) está en rutas_auth.py y la
lógica compartida en registro_servicio.py. Tablas: ver database/init/02-modulos.sql.
"""
from datetime import date, timedelta

from flask import Blueprint, Response, abort, jsonify, request, send_file

from . import correo
from . import registro_servicio as reg
from .db import confirmar, consultar, ejecutar
from .seguridad import login_requerido, rol_requerido, token_worker_requerido, usuario_actual

bp = Blueprint("registro", __name__, url_prefix="/api/registro")
bp_interno = Blueprint("registro_interno", __name__, url_prefix="/api/internal/profesionales")

ESTADOS_LISTABLES = ("pendiente", "rechazado", "activo")


# =============================================================== Panel de administración
@bp.get("/solicitudes")
@rol_requerido("admin")
def listar_solicitudes():
    """Profesionales por estado (por defecto, los pendientes)."""
    estado = request.args.get("estado", "pendiente")
    if estado not in ESTADOS_LISTABLES:
        abort(400, description="Estado no válido.")
    filas = consultar(
        "SELECT c.id, c.nombre, c.email, c.fecha_nacimiento, c.estado, c.creado_en, p.especialidad, "
        "CASE WHEN p.tarjeta_archivo IS NULL THEN 0 ELSE 1 END AS tiene_tarjeta, "
        "p.documentacion_validada "
        "FROM cuentas c LEFT JOIN perfiles_profesionales p ON p.cuenta_id = c.id "
        "WHERE c.rol = 'profesional' AND c.estado = %s ORDER BY c.creado_en, c.id",
        (estado,),
    )
    solicitudes = [
        reg.serializar(f)
        | {
            "tiene_tarjeta": bool(f["tiene_tarjeta"]),
            "documentacion_validada": bool(f["documentacion_validada"]),
        }
        for f in filas
    ]
    return jsonify(solicitudes=solicitudes)


def _profesional_o_404(id_cuenta: int) -> dict:
    cuenta = consultar("SELECT id, nombre, email, rol, estado FROM cuentas WHERE id = %s", (id_cuenta,), uno=True)
    if not cuenta or cuenta["rol"] != "profesional":
        abort(404, description="Solicitud no encontrada.")
    return cuenta


@bp.get("/solicitudes/<int:id_cuenta>/tarjeta")
@rol_requerido("admin")
def ver_tarjeta(id_cuenta):
    """Imagen de la tarjeta profesional (solo administradores)."""
    _profesional_o_404(id_cuenta)
    perfil = consultar("SELECT tarjeta_archivo FROM perfiles_profesionales WHERE cuenta_id = %s", (id_cuenta,), uno=True)
    ruta = reg.ruta_tarjeta(perfil["tarjeta_archivo"]) if perfil else None
    if ruta is None:
        abort(404, description="La solicitud no tiene tarjeta.")
    return send_file(ruta)


@bp.post("/solicitudes/<int:id_cuenta>/aprobar")
@rol_requerido("admin")
def aprobar(id_cuenta):
    _profesional_o_404(id_cuenta)
    if not reg.activar_cuenta(id_cuenta, validado_por=usuario_actual()["id"]):
        return jsonify(error="La solicitud ya no está pendiente."), 409
    return jsonify(mensaje="Profesional aprobado. Se envió el correo de activación.")


@bp.post("/solicitudes/<int:id_cuenta>/rechazar")
@rol_requerido("admin")
def rechazar(id_cuenta):
    cuenta = _profesional_o_404(id_cuenta)
    motivo = str((request.get_json(silent=True) or {}).get("motivo", "")).strip()[:255]
    bloqueada = consultar("SELECT estado FROM cuentas WHERE id = %s", (id_cuenta,), uno=True)
    if not bloqueada or bloqueada["estado"] != "pendiente":
        return jsonify(error="La solicitud ya no está pendiente."), 409
    ejecutar("UPDATE cuentas SET estado = 'rechazado' WHERE id = %s", (id_cuenta,))
    confirmar()
    texto = f"Hola {cuenta['nombre']}. Su solicitud de registro como profesional fue rechazada."
    if motivo:
        texto += f"\nMotivo: {motivo}"
    correo.enviar(cuenta["email"], "Solicitud de registro rechazada", texto)
    return jsonify(mensaje="Solicitud rechazada.")


# =========================================================================== Referidos
@bp.get("/mi-referido")
@login_requerido
def mi_referido():
    cuenta = consultar(
        "SELECT codigo_referido, puntos, premium_hasta FROM cuentas WHERE id = %s", (usuario_actual()["id"],), uno=True
    )
    total = consultar(
        "SELECT COUNT(*) AS total FROM referidos WHERE referidor_id = %s", (usuario_actual()["id"],), uno=True
    )["total"]
    return jsonify(
        codigo=cuenta["codigo_referido"],
        puntos=cuenta["puntos"],
        premium_hasta=reg.a_fecha(cuenta["premium_hasta"]).isoformat() if cuenta["premium_hasta"] else None,
        referidos=total,
        puntos_por_referido=reg.PUNTOS_POR_REFERIDO,
        puntos_por_mes=reg.PUNTOS_POR_MES_PREMIUM,
    )


@bp.post("/canjear")
@login_requerido
def canjear():
    """Canjea puntos por meses de suscripción premium (50 puntos = 1 mes)."""
    meses = (request.get_json(silent=True) or {}).get("meses")
    if isinstance(meses, bool) or not isinstance(meses, int) or not 1 <= meses <= 12:
        abort(400, description="Indique de 1 a 12 meses.")
    id_cuenta = usuario_actual()["id"]
    cuenta = consultar("SELECT puntos, premium_hasta FROM cuentas WHERE id = %s", (id_cuenta,), uno=True)
    costo = meses * reg.PUNTOS_POR_MES_PREMIUM
    if cuenta["puntos"] < costo:
        return jsonify(error=f"Puntos insuficientes: necesita {costo} y tiene {cuenta['puntos']}."), 400
    hoy = date.today()
    base = max(hoy, reg.a_fecha(cuenta["premium_hasta"]) or hoy)
    nuevo = base + timedelta(days=30 * meses)
    ejecutar("UPDATE cuentas SET puntos = puntos - %s, premium_hasta = %s WHERE id = %s", (costo, nuevo, id_cuenta))
    confirmar()
    return jsonify(mensaje=f"Canje realizado. Premium hasta {nuevo.isoformat()}.", premium_hasta=nuevo.isoformat())


# ============================================================ Endpoints del robot (C++)
_COMPLETA = (
    "c.rol = 'profesional' AND c.estado = 'pendiente' "
    "AND p.tarjeta_archivo IS NOT NULL AND p.especialidad IS NOT NULL "
    "AND c.fecha_nacimiento IS NOT NULL AND c.fecha_nacimiento <= %s"
)


@bp_interno.get("/pendientes-validables")
@token_worker_requerido
def por_validar():
    """Ids pendientes cuya documentación estructural aún no fue revisada."""
    filas = consultar(
        "SELECT c.id FROM cuentas c JOIN perfiles_profesionales p ON p.cuenta_id = c.id "
        f"WHERE {_COMPLETA} AND p.documentacion_validada = 0 ORDER BY c.id LIMIT 50",
        (reg.fecha_limite_mayoria(),),
    )
    return Response("".join(f"{f['id']}\n" for f in filas), mimetype="text/plain")


@bp_interno.post("/<int:id_cuenta>/aprobar")
@token_worker_requerido
def validar(id_cuenta):
    """Prevalida documentación; la activación definitiva exige aprobación administrativa."""
    existe = consultar(
        "SELECT c.id, p.tarjeta_archivo FROM cuentas c JOIN perfiles_profesionales p ON p.cuenta_id = c.id "
        f"WHERE c.id = %s AND {_COMPLETA}",
        (id_cuenta, reg.fecha_limite_mayoria()),
        uno=True,
    )
    if not existe or not reg.tarjeta_valida(existe["tarjeta_archivo"]):
        return Response("no aplicable\n", status=409, mimetype="text/plain")
    ejecutar(
        "UPDATE perfiles_profesionales SET documentacion_validada = 1 WHERE cuenta_id = %s",
        (id_cuenta,),
    )
    confirmar()
    return Response("ok\n", mimetype="text/plain")
