"""Cliente HTTP para la API externa del caso (simulada o real)."""
import requests
from flask import current_app


class ErrorApiExterna(RuntimeError):
    pass


def _encabezados() -> dict:
    encabezados = {"Accept": "application/json"}
    llave = current_app.config["EXTERNAL_API_KEY"]
    if llave:
        encabezados["Authorization"] = f"Bearer {llave}"
    return encabezados


def url(ruta: str) -> str:
    return f"{current_app.config['EXTERNAL_API_BASE_URL']}/{ruta.lstrip('/')}"


def _validar_destino(direccion: str):
    base = current_app.config["EXTERNAL_API_BASE_URL"].rstrip("/") + "/"
    if not direccion.startswith(base):
        raise ErrorApiExterna("El destino de la API externa no está permitido.")


def get(direccion: str, params: dict | None = None) -> requests.Response:
    _validar_destino(direccion)
    try:
        respuesta = requests.get(
            direccion, params=params, headers=_encabezados(), timeout=15, allow_redirects=False
        )
        if respuesta.is_redirect:
            raise ErrorApiExterna("La API externa devolvió una redirección no permitida.")
        return respuesta
    except requests.RequestException as error:
        raise ErrorApiExterna(str(error)) from error


def post(direccion: str, cuerpo: dict) -> requests.Response:
    _validar_destino(direccion)
    try:
        respuesta = requests.post(
            direccion, json=cuerpo, headers=_encabezados(), timeout=15, allow_redirects=False
        )
        if respuesta.is_redirect:
            raise ErrorApiExterna("La API externa devolvió una redirección no permitida.")
        return respuesta
    except requests.RequestException as error:
        raise ErrorApiExterna(str(error)) from error
