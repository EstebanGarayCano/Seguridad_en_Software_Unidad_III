import hashlib
import re

from app.registro_servicio import _imagen_png_valida


def _sesion(cliente, app, sid="sid-prueba", csrf="csrf-prueba"):
    falsa = app.extensions["base_falsa"]
    datos = falsa.activar_sesion(sid, csrf)
    respuesta = cliente.get("/api/auth/csrf")
    with cliente.session_transaction() as sesion:
        sesion.update(datos)
    return respuesta, falsa


def test_csrf_rechaza_token_ausente_o_invalido_y_acepta_token_valido(cliente, app):
    respuesta, falsa = _sesion(cliente, app)
    assert respuesta.status_code == 200

    assert cliente.post("/api/auth/salir").status_code == 403
    assert cliente.post(
        "/api/auth/salir", headers={"X-CSRF-Token": "token-falso"}
    ).status_code == 403
    assert cliente.post(
        "/api/auth/salir", headers={"X-CSRF-Token": "csrf-prueba"}
    ).status_code == 200
    assert falsa.sesiones[hashlib.sha256(b"sid-prueba").hexdigest()]["revocada"]


def test_cookie_reproducida_despues_de_logout_no_autentica(cliente, app):
    respuesta, _ = _sesion(cliente, app)
    cookie = cliente.get_cookie("hs_sesion").value
    csrf = respuesta.get_json()["csrf_token"]

    with cliente.session_transaction() as sesion:
        sesion["_csrf_token"] = csrf
    assert cliente.post(
        "/api/auth/salir", headers={"X-CSRF-Token": csrf}
    ).status_code == 200

    cliente.set_cookie("hs_sesion", cookie)
    assert cliente.get("/api/auth/yo").status_code == 401


def test_bloquea_login_por_cuenta_de_intentos_compartida(cliente):
    carga = {"email": "usuario@healthsync.test", "password": "incorrecta"}
    token = cliente.get("/api/auth/csrf").get_json()["csrf_token"]
    encabezados = {"X-CSRF-Token": token}
    for _ in range(12):
        assert cliente.post("/api/auth/ingresar", json=carga, headers=encabezados).status_code == 401
    assert cliente.post("/api/auth/ingresar", json=carga, headers=encabezados).status_code == 429


def test_seed_falla_explicitamente_sin_seed_password(monkeypatch):
    from app import seed

    monkeypatch.delenv("SEED_PASSWORD", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    try:
        seed.main()
    except SystemExit as error:
        assert "SEED_PASSWORD" in str(error)
    else:
        raise AssertionError("El seed debía detenerse sin credenciales.")


def test_registro_publico_rechaza_rol_administrador(cliente):
    token = cliente.get("/api/auth/csrf").get_json()["csrf_token"]
    respuesta = cliente.post(
        "/api/auth/registro",
        headers={"X-CSRF-Token": token},
        json={
            "nombre": "Intruso",
            "email": "intruso@example.test",
            "password": "Password123!",
            "fecha_nacimiento": "1990-01-01",
            "rol": "admin",
        },
    )
    assert respuesta.status_code == 403


def test_cuenta_de_otro_usuario_no_es_accesible(cliente, app):
    _sesion(cliente, app)
    assert cliente.get("/api/cuentas/2").status_code == 404


def test_login_entrega_correo_por_parametro(cliente, app, monkeypatch):
    consultas = []
    falsa = app.extensions["base_falsa"]
    original = falsa.consultar

    def registrar_consulta(sql, parametros=(), uno=False):
        if "FROM cuentas WHERE email = %s" in sql:
            consultas.append((sql, parametros))
        return original(sql, parametros, uno)

    from app import rutas_auth

    monkeypatch.setattr(rutas_auth, "consultar", registrar_consulta)
    token = cliente.get("/api/auth/csrf").get_json()["csrf_token"]
    cliente.post(
        "/api/auth/ingresar",
        json={"email": "x' OR 1=1 --", "password": "incorrecta"},
        headers={"X-CSRF-Token": token},
    )
    assert consultas[0][1] == ("x' or 1=1 --",)


def test_todas_las_rutas_mutantes_autenticadas_exigen_csrf(app, cliente):
    mutantes = {"POST", "PUT", "PATCH", "DELETE"}
    revisadas = 0
    for regla in app.url_map.iter_rules():
        metodos = mutantes.intersection(regla.methods)
        if not metodos or regla.rule.startswith("/api/internal/"):
            continue
        ruta = re.sub(r"<(?:[^:>]+:)?[^>]+>", "1", regla.rule)
        for metodo in metodos:
            respuesta = cliente.open(ruta, method=metodo)
            assert respuesta.status_code == 403, (metodo, regla.rule, respuesta.status_code)
        revisadas += 1
    assert revisadas >= 15


def test_hashes_md5_heredados_no_autentican():
    from app.seguridad import verificar_password

    assert verificar_password("2eb8eaf6d8e16f3ac8d49c2ea99b4b8a", "prueba123") is False


def test_tarjeta_truncada_no_pasa_validacion_estructural():
    assert _imagen_png_valida(b"\x89PNG\r\n\x1a\n") is False
