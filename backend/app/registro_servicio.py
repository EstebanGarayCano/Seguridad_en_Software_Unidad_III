"""Lógica compartida del módulo de Registro y verificación (Esteban).

Usada por rutas_auth.py (registro), rutas_registro.py (panel admin, referidos) y por los
endpoints internos del robot de validación.
"""
import re
import secrets
from datetime import date, datetime
from pathlib import Path

from flask import abort, current_app

from . import correo
from .db import confirmar, consultar, ejecutar

PUNTOS_POR_REFERIDO = 10
PUNTOS_POR_MES_PREMIUM = 50
EDAD_MINIMA_VALIDACION_AUTOMATICA = 18  # el robot solo valida profesionales mayores de edad
_ALFABETO_CODIGO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sin caracteres ambiguos (0/O, 1/I)
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ------------------------------------------------------------------ Validaciones
def validar_nombre(valor) -> str:
    nombre = str(valor or "").strip()
    if not 2 <= len(nombre) <= 120:
        abort(400, description="El nombre debe tener entre 2 y 120 caracteres.")
    return nombre


def validar_email(valor) -> str:
    email = str(valor or "").strip().lower()
    if len(email) > 254 or not _EMAIL.match(email):
        abort(400, description="El correo no es válido.")
    return email


def validar_password(valor) -> str:
    password = str(valor or "")
    if not 8 <= len(password) <= 1024:
        abort(400, description="La contraseña debe tener entre 8 y 1024 caracteres.")
    return password


def validar_fecha_nacimiento(valor) -> date:
    try:
        fecha = date.fromisoformat(str(valor or "").strip())
    except ValueError:
        abort(400, description="La fecha de nacimiento debe tener el formato AAAA-MM-DD.")
    hoy = date.today()
    if fecha > hoy or fecha.year < hoy.year - 120:
        abort(400, description="La fecha de nacimiento no es válida.")
    return fecha


def a_fecha(valor):
    """Normaliza un valor de la base (date, datetime o texto ISO) a date; None si está vacío."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    return date.fromisoformat(str(valor)[:10])


def fecha_limite_mayoria() -> date:
    """Fecha de nacimiento máxima para ser mayor de edad hoy."""
    hoy = date.today()
    try:
        return hoy.replace(year=hoy.year - EDAD_MINIMA_VALIDACION_AUTOMATICA)
    except ValueError:  # 29 de febrero
        return hoy.replace(year=hoy.year - EDAD_MINIMA_VALIDACION_AUTOMATICA, day=28)


def serializar(fila: dict) -> dict:
    """Convierte fechas a texto ISO para devolverlas en JSON."""
    salida = {}
    for clave, valor in fila.items():
        if clave == "password_hash":
            continue
        salida[clave] = valor.isoformat() if isinstance(valor, (date, datetime)) else valor
    return salida


# ---------------------------------------------------------------- Tarjeta profesional
def guardar_tarjeta(archivo) -> str:
    """Valida la firma real de la imagen y la guarda con un nombre interno."""
    carpeta = Path(current_app.config["UPLOAD_DIR"]) / "tarjetas"
    carpeta.mkdir(parents=True, exist_ok=True)
    contenido = archivo.stream.read()
    archivo.stream.seek(0)
    if _imagen_png_valida(contenido):
        extension = ".png"
    elif _imagen_jpeg_valida(contenido):
        extension = ".jpg"
    else:
        abort(400, description="La tarjeta debe ser una imagen PNG o JPEG válida.")
    nombre = secrets.token_hex(16) + extension
    destino = (carpeta / nombre).resolve()
    if destino.parent != carpeta.resolve():
        raise RuntimeError("Destino de tarjeta fuera del directorio permitido.")
    archivo.save(destino)
    return nombre


def _imagen_png_valida(contenido: bytes) -> bool:
    firma = b"\x89PNG\r\n\x1a\n"
    if not contenido.startswith(firma) or len(contenido) < 45:
        return False
    posicion = len(firma)
    ancho = alto = 0
    encontro_final = False
    while posicion + 12 <= len(contenido):
        longitud = int.from_bytes(contenido[posicion:posicion + 4], "big")
        tipo = contenido[posicion + 4:posicion + 8]
        fin = posicion + 12 + longitud
        if longitud > len(contenido) - posicion - 12 or fin > len(contenido):
            return False
        if tipo == b"IHDR":
            if longitud != 13:
                return False
            ancho = int.from_bytes(contenido[posicion + 8:posicion + 12], "big")
            alto = int.from_bytes(contenido[posicion + 12:posicion + 16], "big")
        if tipo == b"IEND":
            encontro_final = longitud == 0 and fin == len(contenido)
            break
        posicion = fin
    return encontro_final and 1 <= ancho <= 10000 and 1 <= alto <= 10000


def _imagen_jpeg_valida(contenido: bytes) -> bool:
    return len(contenido) >= 100 and contenido.startswith(b"\xff\xd8") and contenido.endswith(b"\xff\xd9")


def tarjeta_valida(nombre: str) -> bool:
    ruta = ruta_tarjeta(nombre)
    if ruta is None:
        return False
    contenido = ruta.read_bytes()
    return len(contenido) <= 5 * 1024 * 1024 and (
        _imagen_png_valida(contenido) or _imagen_jpeg_valida(contenido)
    )


def ruta_tarjeta(nombre: str):
    """Ruta de una tarjeta guardada; None si no existe."""
    if not nombre or Path(nombre).name != nombre:
        return None
    carpeta = (Path(current_app.config["UPLOAD_DIR"]) / "tarjetas").resolve()
    ruta = (carpeta / nombre).resolve()
    return ruta if ruta.parent == carpeta and ruta.is_file() else None


def borrar_tarjeta(nombre: str):
    ruta = ruta_tarjeta(nombre)
    if ruta:
        ruta.unlink(missing_ok=True)


# ------------------------------------------------------------------------ Referidos
def generar_codigo_referido() -> str:
    for _ in range(20):
        codigo = "".join(secrets.choice(_ALFABETO_CODIGO) for _ in range(8))
        if not consultar("SELECT id FROM cuentas WHERE codigo_referido = %s", (codigo,), uno=True):
            return codigo
    raise RuntimeError("No se pudo generar un código de referido único.")


def buscar_referidor(codigo: str):
    """Cuenta activa dueña del código, o None."""
    codigo = (codigo or "").strip().upper()
    if not codigo:
        return None
    return consultar(
        "SELECT id FROM cuentas WHERE codigo_referido = %s AND estado = 'activo'", (codigo,), uno=True
    )


def _otorgar_referido(cuenta: dict):
    """Suma puntos al referidor cuando el referido completa su registro (queda activo)."""
    referidor_id = cuenta.get("referido_por")
    if not referidor_id:
        return
    if consultar("SELECT id FROM referidos WHERE referido_id = %s", (cuenta["id"],), uno=True):
        return
    referidor = consultar("SELECT id FROM cuentas WHERE id = %s AND estado = 'activo'", (referidor_id,), uno=True)
    if not referidor:
        return
    ejecutar(
        "INSERT INTO referidos (referidor_id, referido_id, puntos) VALUES (%s, %s, %s)",
        (referidor_id, cuenta["id"], PUNTOS_POR_REFERIDO),
    )
    ejecutar("UPDATE cuentas SET puntos = puntos + %s WHERE id = %s", (PUNTOS_POR_REFERIDO, referidor_id))


# --------------------------------------------------------------------- Activación
def activar_cuenta(id_cuenta: int, validado_por=None) -> bool:
    """Pasa una cuenta de 'pendiente' a 'activo' en una sola transacción.

    Asigna su código de referido, otorga los puntos al referidor, confirma y envía el
    correo de activación. Devuelve False si la cuenta no existe o ya no está pendiente
    (por ejemplo, el robot y un administrador la procesaron a la vez).
    """
    cuenta = consultar(
        "SELECT id, nombre, email, rol, estado, referido_por, codigo_referido "
        "FROM cuentas WHERE id = %s",
        (id_cuenta,),
        uno=True,
    )
    if not cuenta or cuenta["estado"] != "pendiente":
        return False
    codigo = cuenta["codigo_referido"] or generar_codigo_referido()
    ejecutar("UPDATE cuentas SET estado = 'activo', codigo_referido = %s WHERE id = %s", (codigo, id_cuenta))
    if cuenta["rol"] == "profesional":
        ejecutar(
            "UPDATE perfiles_profesionales SET validado_en = CURRENT_TIMESTAMP, validado_por = %s WHERE cuenta_id = %s",
            (validado_por, id_cuenta),
        )
    _otorgar_referido(cuenta)
    confirmar()

    correo.enviar(
        cuenta["email"],
        "Su cuenta de HealthSync está activa",
        f"Hola {cuenta['nombre']}.\n\nSu cuenta fue activada y ya puede iniciar sesión.\n"
        f"Su código de referido es: {codigo}\n"
        f"Compártalo: por cada persona que se registre con él, usted acumula {PUNTOS_POR_REFERIDO} puntos "
        f"({PUNTOS_POR_MES_PREMIUM} puntos = 1 mes de suscripción premium).",
    )
    return True
