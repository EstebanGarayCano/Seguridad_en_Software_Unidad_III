"""Registro, inicio y cierre de sesión (Esteban)."""
from flask import Blueprint, abort, current_app, jsonify, request, session

from . import correo
from . import registro_servicio as reg
from .db import confirmar, consultar, ejecutar
from .db import conexion
from .seguridad import (
    crear_sesion,
    hashear_password,
    ingreso_bloqueado,
    limpiar_ingresos,
    login_requerido,
    registrar_fallo_ingreso,
    revocar_sesion,
    token_csrf,
    usuario_actual,
    verificar_password,
)

bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _datos() -> dict:
    return request.get_json(silent=True) or request.form.to_dict()


@bp.post("/registro")
def registro():
    """Registra un paciente (queda activo) o un profesional (queda pendiente de validación).

    Acepta JSON o multipart/form-data. El profesional debe enviar `especialidad` y el archivo
    `tarjeta` (PNG/JPEG, máx. 5 MB). `codigo_referido` es opcional.
    """
    datos = _datos()
    nombre = reg.validar_nombre(datos.get("nombre"))
    email = reg.validar_email(datos.get("email"))
    password = reg.validar_password(datos.get("password"))
    fecha_nacimiento = reg.validar_fecha_nacimiento(datos.get("fecha_nacimiento"))

    rol = datos.get("rol", "")
    roles = current_app.config["CASO"]["roles"]
    configuracion_rol = roles.get(rol)
    if not configuracion_rol or not configuracion_rol.get("registro_publico"):
        abort(403, description="Ese rol no admite registro público.")
    requiere_aprobacion = bool(configuracion_rol.get("requiere_aprobacion"))

    especialidad = None
    archivo = None
    if rol == "profesional":
        especialidad = str(datos.get("especialidad", "")).strip()
        if not 2 <= len(especialidad) <= 80:
            abort(400, description="La especialidad es obligatoria (2 a 80 caracteres).")
        archivo = request.files.get("tarjeta")
        if archivo is None or not archivo.filename:
            abort(400, description="Los profesionales deben adjuntar la foto de su tarjeta profesional.")

    codigo = str(datos.get("codigo_referido", "")).strip()
    referidor = None
    if codigo:
        referidor = reg.buscar_referidor(codigo)
        if not referidor:
            abort(400, description="El código de referido no es válido.")

    if consultar("SELECT id FROM cuentas WHERE email = %s", (email,), uno=True):
        return jsonify(error="El correo ya está registrado."), 409

    nombre_tarjeta = reg.guardar_tarjeta(archivo) if archivo is not None else None
    try:
        id_cuenta = ejecutar(
            "INSERT INTO cuentas (nombre, email, password_hash, rol, estado, fecha_nacimiento, referido_por) "
            "VALUES (%s, %s, %s, %s, 'pendiente', %s, %s)",
            (nombre, email, hashear_password(password), rol, fecha_nacimiento, referidor["id"] if referidor else None),
        )
        if rol == "profesional":
            ejecutar(
                "INSERT INTO perfiles_profesionales (cuenta_id, especialidad, tarjeta_archivo) VALUES (%s, %s, %s)",
                (id_cuenta, especialidad, nombre_tarjeta),
            )
        if requiere_aprobacion:
            confirmar()
            texto = "Su solicitud fue recibida. Su cuenta se activará cuando se validen sus credenciales."
            correo.enviar(email, "Solicitud de registro recibida", f"Hola {nombre}. {texto}")
        else:
            reg.activar_cuenta(id_cuenta)  # confirma y envía el correo de activación
            texto = "Su cuenta fue creada y ya puede iniciar sesión."
    except Exception:
        conexion().rollback()
        if nombre_tarjeta:
            reg.borrar_tarjeta(nombre_tarjeta)
        raise
    return jsonify(mensaje=texto), 201


@bp.post("/ingresar")
def ingresar():
    datos = _datos()
    email = str(datos.get("email", "")).strip().lower()
    password = str(datos.get("password", ""))
    if not email or len(email) > 254 or not password or len(password) > 1024:
        return jsonify(error="Correo o contraseña incorrectos."), 401
    if ingreso_bloqueado(email):
        respuesta = jsonify(error="Demasiados intentos. Inténtelo más tarde.")
        respuesta.status_code = 429
        respuesta.headers["Retry-After"] = str(current_app.config["LOGIN_VENTANA_SEGUNDOS"])
        return respuesta

    cuenta = consultar("SELECT * FROM cuentas WHERE email = %s", (email,), uno=True)
    valido = verificar_password(cuenta["password_hash"], password) if cuenta else False
    if not cuenta or not valido:
        registrar_fallo_ingreso(email)
        return jsonify(error="Correo o contraseña incorrectos."), 401
    if cuenta["estado"] != "activo":
        registrar_fallo_ingreso(email)
        return jsonify(error=f"La cuenta está en estado '{cuenta['estado']}'."), 403

    limpiar_ingresos(email)
    token = crear_sesion(cuenta)
    return jsonify(usuario=reg.serializar(cuenta), csrf_token=token)


@bp.post("/salir")
@login_requerido
def salir():
    revocar_sesion()
    return jsonify(mensaje="Sesión cerrada.")


@bp.get("/yo")
@login_requerido
def yo():
    return jsonify(usuario=usuario_actual())


@bp.get("/csrf")
def csrf():
    return jsonify(csrf_token=token_csrf())
