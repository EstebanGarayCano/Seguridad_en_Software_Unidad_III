"""Alertas de salud: umbrales y endpoints internos del robot de monitoreo.
Responsable: Samuel.
Tablas: ver database/init/02-modulos.sql. Acceso a BD: app/db.py. Autorización: app/seguridad.py
(login_requerido, rol_requerido). Registre aquí SOLO las rutas de su módulo.
"""
from decimal import Decimal, InvalidOperation

import mysql.connector
from flask import Blueprint, abort, current_app, jsonify, request

from . import correo
from .db import conexion, confirmar, consultar, ejecutar
from .seguridad import (
    login_requerido,
    rol_requerido,
    token_worker_requerido,
    usuario_actual,
)

bp = Blueprint("alertas", __name__, url_prefix="/api/alertas")
bp_interno = Blueprint("alertas_interno", __name__, url_prefix="/api/internal/alertas")

METRICAS = {
    "heart-rate": (0, 300),
    "step-count": (0, 1_000_000),
    "oxygen-saturation": (0, 100),
    "sleep-duration": (0, 48),
}
OPERADORES = {"mayor", "menor"}


def _datos_json() -> dict:
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        abort(400, description="El cuerpo debe ser un objeto JSON.")
    return datos


def _validar_metrica(valor) -> str:
    if valor not in METRICAS:
        abort(400, description="La métrica indicada no es válida.")
    return valor


def _validar_operador(valor) -> str:
    if valor not in OPERADORES:
        abort(400, description="El operador indicado no es válido.")
    return valor


def _validar_umbral(metrica: str, valor) -> Decimal:
    if isinstance(valor, bool):
        abort(400, description="El umbral debe ser un número real.")
    try:
        umbral = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError):
        abort(400, description="El umbral debe ser un número real.")
    minimo, maximo = METRICAS[metrica]
    if not umbral.is_finite() or umbral < minimo or umbral > maximo:
        abort(
            400,
            description=f"El umbral para {metrica} debe estar entre {minimo} y {maximo}.",
        )
    return umbral


def _validar_booleano(valor, campo: str) -> bool:
    if not isinstance(valor, bool):
        abort(400, description=f"{campo} debe ser verdadero o falso.")
    return valor


def _validar_profesional(profesional_id) -> int:
    if isinstance(profesional_id, bool) or not isinstance(profesional_id, int) or profesional_id <= 0:
        abort(400, description="El identificador del profesional debe ser un entero positivo.")
    profesional = consultar(
        "SELECT id FROM cuentas "
        "WHERE id = %s AND rol = 'profesional' AND estado = 'activo'",
        (profesional_id,),
        uno=True,
    )
    if not profesional:
        abort(400, description="El profesional indicado no existe o no está activo.")
    return profesional_id


def _alerta_o_404(alerta_id: int, paciente_id: int) -> dict:
    alerta = consultar(
        "SELECT id, paciente_id, metrica, operador, umbral, "
        "notificar_profesional, profesional_id, activa, creado_en "
        "FROM alertas WHERE id = %s AND paciente_id = %s",
        (alerta_id, paciente_id),
        uno=True,
    )
    if not alerta:
        abort(404, description="Alerta no encontrada.")
    return alerta


def _rollback_y_error(error: mysql.connector.Error):
    current_app.logger.exception("Error de base de datos en el módulo de alertas")
    try:
        conexion().rollback()
    except mysql.connector.Error:
        current_app.logger.exception("No fue posible revertir la transacción de alertas")
    return jsonify(error="No fue posible completar la operación de alertas."), 500


def _serializar_alerta(alerta: dict) -> dict:
    return {
        "id": alerta["id"],
        "metrica": alerta["metrica"],
        "operador": alerta["operador"],
        "umbral": float(alerta["umbral"]),
        "notificar_profesional": bool(alerta["notificar_profesional"]),
        "profesional_id": alerta["profesional_id"],
        "activa": bool(alerta["activa"]),
        "creado_en": alerta["creado_en"],
    }


@bp.get("")
@login_requerido
@rol_requerido("paciente")
def listar():
    paciente_id = usuario_actual()["id"]
    try:
        alertas = consultar(
            "SELECT id, metrica, operador, umbral, notificar_profesional, "
            "profesional_id, activa, creado_en "
            "FROM alertas WHERE paciente_id = %s ORDER BY creado_en DESC, id DESC",
            (paciente_id,),
        )
        disparos = consultar(
            "SELECT ad.id, ad.alerta_id, ad.valor, ad.disparada_en, a.metrica "
            "FROM alertas_disparos ad "
            "JOIN alertas a ON a.id = ad.alerta_id "
            "WHERE a.paciente_id = %s "
            "ORDER BY ad.disparada_en DESC, ad.id DESC LIMIT 50",
            (paciente_id,),
        )
    except mysql.connector.Error as error:
        return _rollback_y_error(error)
    return jsonify(
        alertas=[_serializar_alerta(alerta) for alerta in alertas],
        historial=[
            {
                "id": disparo["id"],
                "alerta_id": disparo["alerta_id"],
                "metrica": disparo["metrica"],
                "valor": float(disparo["valor"]),
                "disparada_en": disparo["disparada_en"],
            }
            for disparo in disparos
        ],
    )


@bp.post("")
@login_requerido
@rol_requerido("paciente")
def crear():
    datos = _datos_json()
    paciente_id = usuario_actual()["id"]
    metrica = _validar_metrica(datos.get("metrica"))
    operador = _validar_operador(datos.get("operador"))
    umbral = _validar_umbral(metrica, datos.get("umbral"))
    notificar_profesional = _validar_booleano(
        datos.get("notificar_profesional", False),
        "notificar_profesional",
    )
    profesional_id = None
    if notificar_profesional:
        try:
            profesional_id = _validar_profesional(datos.get("profesional_id"))
        except mysql.connector.Error as error:
            return _rollback_y_error(error)

    try:
        alerta_id = ejecutar(
            "INSERT INTO alertas "
            "(paciente_id, metrica, operador, umbral, notificar_profesional, profesional_id, activa) "
            "VALUES (%s, %s, %s, %s, %s, %s, 1)",
            (
                paciente_id,
                metrica,
                operador,
                umbral,
                int(notificar_profesional),
                profesional_id,
            ),
        )
        confirmar()
        alerta = consultar(
            "SELECT id, metrica, operador, umbral, notificar_profesional, "
            "profesional_id, activa, creado_en "
            "FROM alertas WHERE id = %s AND paciente_id = %s",
            (alerta_id, paciente_id),
            uno=True,
        )
    except mysql.connector.Error as error:
        return _rollback_y_error(error)
    return jsonify(alerta=_serializar_alerta(alerta)), 201


@bp.put("/<int:alerta_id>")
@login_requerido
@rol_requerido("paciente")
def actualizar(alerta_id: int):
    datos = _datos_json()
    paciente_id = usuario_actual()["id"]
    permitidos = {"operador", "umbral", "notificar_profesional", "profesional_id", "activa"}
    cambios = {campo: valor for campo, valor in datos.items() if campo in permitidos}
    if not cambios:
        abort(400, description="No hay campos de alerta para actualizar.")

    try:
        alerta = _alerta_o_404(alerta_id, paciente_id)
        operador = (
            _validar_operador(cambios["operador"])
            if "operador" in cambios
            else alerta["operador"]
        )
        umbral = (
            _validar_umbral(alerta["metrica"], cambios["umbral"])
            if "umbral" in cambios
            else alerta["umbral"]
        )
        notificar_profesional = (
            _validar_booleano(
                cambios["notificar_profesional"],
                "notificar_profesional",
            )
            if "notificar_profesional" in cambios
            else bool(alerta["notificar_profesional"])
        )
        activa = (
            _validar_booleano(cambios["activa"], "activa")
            if "activa" in cambios
            else bool(alerta["activa"])
        )

        if notificar_profesional:
            profesional_id = cambios.get("profesional_id", alerta["profesional_id"])
            profesional_id = _validar_profesional(profesional_id)
        else:
            profesional_id = None

        ejecutar(
            "UPDATE alertas SET operador = %s, umbral = %s, "
            "notificar_profesional = %s, profesional_id = %s, activa = %s "
            "WHERE id = %s AND paciente_id = %s",
            (
                operador,
                umbral,
                int(notificar_profesional),
                profesional_id,
                int(activa),
                alerta_id,
                paciente_id,
            ),
        )
        confirmar()
        actualizada = _alerta_o_404(alerta_id, paciente_id)
    except mysql.connector.Error as error:
        return _rollback_y_error(error)
    return jsonify(alerta=_serializar_alerta(actualizada))


@bp.delete("/<int:alerta_id>")
@login_requerido
@rol_requerido("paciente")
def eliminar(alerta_id: int):
    paciente_id = usuario_actual()["id"]
    try:
        _alerta_o_404(alerta_id, paciente_id)
        ejecutar(
            "UPDATE alertas SET activa = 0 WHERE id = %s AND paciente_id = %s",
            (alerta_id, paciente_id),
        )
        confirmar()
    except mysql.connector.Error as error:
        return _rollback_y_error(error)
    return jsonify(mensaje="Alerta eliminada.")


def _cuerpo_correo(alerta: dict) -> str:
    condicion = "supera" if alerta["operador"] == "mayor" else "está por debajo de"
    return (
        "HealthSync detectó una lectura de una métrica configurada.\n"
        f"Métrica: {alerta['metrica']}\n"
        f"Condición: {condicion} el umbral configurado ({alerta['umbral']}).\n"
        "Revise la plataforma para consultar el detalle y tomar las medidas apropiadas."
    )


@bp_interno.post("/evaluar")
@token_worker_requerido
def evaluar():
    evaluadas = 0
    disparadas = 0
    omitidas = 0
    try:
        alertas = consultar(
            "SELECT a.id, a.paciente_id, a.metrica, a.operador, a.umbral, "
            "a.notificar_profesional, a.profesional_id, "
            "paciente.email AS paciente_email "
            "FROM alertas a "
            "JOIN cuentas paciente ON paciente.id = a.paciente_id "
            "WHERE a.activa = 1 "
            "AND paciente.rol = 'paciente' AND paciente.estado = 'activo' "
            "ORDER BY a.id",
        )
        for alerta in alertas:
            evaluadas += 1
            metrica = consultar(
                "SELECT id, valor FROM metricas "
                "WHERE paciente_id = %s AND tipo = %s "
                "ORDER BY medido_en DESC, id DESC LIMIT 1",
                (alerta["paciente_id"], alerta["metrica"]),
                uno=True,
            )
            if not metrica:
                omitidas += 1
                continue

            valor = Decimal(str(metrica["valor"]))
            umbral = Decimal(str(alerta["umbral"]))
            cumple = (
                valor > umbral
                if alerta["operador"] == "mayor"
                else valor < umbral
            )
            if not cumple:
                omitidas += 1
                continue

            try:
                ejecutar(
                    "INSERT INTO alertas_disparos (alerta_id, metrica_id, valor) "
                    "VALUES (%s, %s, %s)",
                    (alerta["id"], metrica["id"], valor),
                )
                confirmar()
            except mysql.connector.IntegrityError as error:
                conexion().rollback()
                if error.errno == 1062:
                    omitidas += 1
                    continue
                raise

            disparadas += 1
            cuerpo = _cuerpo_correo(alerta)
            correo.enviar(
                alerta["paciente_email"],
                "Alerta de salud de HealthSync",
                cuerpo,
            )

            if alerta["notificar_profesional"] and alerta["profesional_id"] is not None:
                consentimiento = consultar(
                    "SELECT 1 AS permitido FROM consentimientos "
                    "WHERE paciente_id = %s AND profesional_id = %s "
                    "AND tipo = 'alertas' AND otorgado = 1",
                    (alerta["paciente_id"], alerta["profesional_id"]),
                    uno=True,
                )
                profesional = consultar(
                    "SELECT email FROM cuentas "
                    "WHERE id = %s AND rol = 'profesional' AND estado = 'activo'",
                    (alerta["profesional_id"],),
                    uno=True,
                )
                if consentimiento and profesional:
                    correo.enviar(
                        profesional["email"],
                        "Alerta de un paciente vinculado",
                        cuerpo,
                    )
    except mysql.connector.Error as error:
        return _rollback_y_error(error)

    return jsonify(
        evaluadas=evaluadas,
        disparadas=disparadas,
        omitidas=omitidas,
    )
