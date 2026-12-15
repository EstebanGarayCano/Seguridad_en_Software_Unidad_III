import importlib.util
from pathlib import Path


def _cargar_app(monkeypatch):
    monkeypatch.setenv("EXTERNAL_API_KEY", "token-compartido-de-prueba-123456")
    ruta = Path(__file__).resolve().parents[1] / "app.py"
    especificacion = importlib.util.spec_from_file_location("mock_api_pruebas", ruta)
    modulo = importlib.util.module_from_spec(especificacion)
    especificacion.loader.exec_module(modulo)
    return modulo.app


def test_mock_rechaza_bearer_incorrecto(monkeypatch):
    cliente = _cargar_app(monkeypatch).test_client()
    respuesta = cliente.get(
        "/openmhealth/v1/dataPoints?schema=heart-rate&usuario=1",
        headers={"Authorization": "Bearer incorrecto"},
    )
    assert respuesta.status_code == 401


def test_mock_acepta_bearer_valido(monkeypatch):
    cliente = _cargar_app(monkeypatch).test_client()
    respuesta = cliente.get(
        "/openmhealth/v1/dataPoints?schema=heart-rate&usuario=1",
        headers={"Authorization": "Bearer token-compartido-de-prueba-123456"},
    )
    assert respuesta.status_code == 200
