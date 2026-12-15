# Resumen de remediación HealthSync

Rama validada: `fix/remediaciones-u5`. Este archivo es temporal y no debe incluirse en el commit.

## Metodología

Cada amenaza se clasificó con STRIDE y CWE. Se revisaron las rutas Flask registradas, los componentes Vue, los workers C++, los Dockerfiles, Compose, Nginx, el esquema MySQL y el simulador externo.

## Hallazgos H01-H09

### H01 - CSRF personalizado

- STRIDE/CWE: Manipulación / CWE-352.
- Causa raíz: no había una protección CSRF global; algunas rutas mutantes dependían solo de cookies.
- Solución: validación global con `X-CSRF-Token` y `hmac.compare_digest` para todos los métodos POST, PUT, PATCH y DELETE, incluido login, registro y logout. Los endpoints internos se autentican por token de worker; `/mock-api` es sin estado y no usa cookies.
- Archivos: `backend/app/__init__.py`, `backend/app/seguridad.py`, `backend/app/rutas_auth.py`, `frontend/src/api.js`.
- Antes: una petición mutante alcanzaba la vista sin comprobación CSRF.
- Después:

```python
if not recibido or not hmac.compare_digest(recibido, esperado):
    return jsonify(error="Token CSRF ausente o inválido."), 403
```

- Prueba: `test_todas_las_rutas_mutantes_autenticadas_exigen_csrf`; login sin token devuelve 403 y con token devuelve 200.

### H02 - Credencial semilla predeterminada

- STRIDE/CWE: Suplantación, Elevación de privilegios / CWE-798.
- Causa raíz: `SEED_PASSWORD` y otras credenciales tenían respaldos literales.
- Solución: credenciales obligatorias y con longitud mínima, rechazo de valores conocidos, seed solo bajo perfil Compose, rotación de hashes al ejecutar explícitamente el seed y valores marcadores en `.env.example`.
- Archivos: `backend/app/seed.py`, `backend/app/seed_modulos.py`, `backend/app/config.py`, `.env.example`, `docker-compose.yml`.
- Antes: `os.environ.get("SEED_PASSWORD", "prueba123")`.
- Después:

```python
if len(seed_password) < 12 or seed_password == "prueba123":
    raise SystemExit("El seed requiere credenciales fuertes.")
```

- Los hashes MD5 heredados ya no autentican. Ejecutar una vez el perfil `seed` rota las cuentas gestionadas.
- Prueba: `test_seed_falla_explicitamente_sin_seed_password` y rechazo de hashes heredados.

### H03 - Contenedores privilegiados

- STRIDE/CWE: Elevación de privilegios / CWE-250.
- Causa raíz: backend, worker y Nginx ejecutaban como root; Compose no reducía capacidades.
- Solución: usuarios no root en backend, mock, worker y Nginx; worker multietapa; Nginx en 8080/8443; `no-new-privileges:true` y `cap_drop: [ALL]`.
- Archivos: `backend/Dockerfile`, `worker/Dockerfile`, `frontend/Dockerfile`, `mock-api/Dockerfile`, `docker-compose.yml`.
- Antes: `FROM nginx:1.30-alpine` sin `USER`.
- Después: configuración de permisos y `USER nginx`.

### H04 - CSP y cabeceras duplicadas

- STRIDE/CWE: Manipulación / CWE-693, CWE-79.
- Causa raíz: política permissiva con `unsafe-inline` y cabeceras repartidas entre Flask y Nginx.
- Solución: CSP estricta sin estilos inline, estilos Vue locales, eliminación de `v-html`, `server_tokens off` y cabeceras centralizadas en Nginx.
- Archivos: `frontend/nginx.conf`, `frontend/nginx-main.conf`, componentes Vue.
- Antes: `style-src 'self' 'unsafe-inline'`.
- Después: `style-src 'self'`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` y `Permissions-Policy`.

### H05 - HTTP en claro y cookie sin Secure

- STRIDE/CWE: Divulgación, Suplantación / CWE-319, CWE-614.
- Causa raíz: Nginx exponía HTTP y las cookies podían usarse sin TLS.
- Solución: HTTPS TLS 1.2/1.3 en 8443, redirect 301 desde 8080, certificado local autofirmado en runtime, HSTS solo HTTPS y cookie `Secure; HttpOnly; SameSite=Lax`.
- Archivos: `frontend/nginx.conf`, `frontend/entrypoint.sh`, `frontend/nginx-main.conf`, `backend/app/config.py`, `docker-compose.yml`.
- Antes: `SESSION_COOKIE_HTTPONLY=False`, sin configuración `Secure`.
- Después:

```python
"SESSION_COOKIE_HTTPONLY": True,
"SESSION_COOKIE_SECURE": True,
"SESSION_COOKIE_SAMESITE": "Lax",
```

- Integración: HTTPS 200, redirect 301, HSTS presente y los tres atributos de cookie presentes.

### H06 - Revocación de sesión

- STRIDE/CWE: Suplantación, Repudio / CWE-613.
- Causa raíz: la cookie firmada seguía siendo válida después de `session.clear()`.
- Solución: tabla `sesiones` con hash de `sid`, cuenta, expiración y revocación; validación MySQL por petición; logout revoca el registro.
- Archivos: `backend/app/seguridad.py`, `backend/app/rutas_auth.py`, `backend/app/db.py`, `database/init/03-seguridad.sql`.
- Antes: `session.clear()`.
- Después:

```python
UPDATE sesiones SET revocada_en = UTC_TIMESTAMP()
WHERE sid_hash = %s AND revocada_en IS NULL
```

- Prueba: reproducir la cookie capturada después del logout devuelve HTTP 401.

### H07 - Rate limiting por proceso

- STRIDE/CWE: Denegación de servicio, Suplantación / CWE-307.
- Causa raíz: el contador local por worker podía evadirse entre procesos.
- Solución: tabla `intentos_ingreso` con clave hash IP/correo, contador, ventana TTL, `ON DUPLICATE KEY UPDATE`, limpieza de ventanas vencidas y `Retry-After`.
- Archivos: `backend/app/seguridad.py`, `backend/app/rutas_auth.py`, `database/init/03-seguridad.sql`.
- Prueba: los primeros 12 intentos devuelven 401; el siguiente devuelve 429.

### H08 - Bearer débil en simulador

- STRIDE/CWE: Suplantación / CWE-287.
- Causa raíz: cualquier texto no vacío después de `Bearer ` era aceptado.
- Solución: `EXTERNAL_API_KEY` compartido, longitud mínima y comparación `hmac.compare_digest`; mock no publica puertos al host.
- Archivos: `mock-api/app.py`, `backend/app/config.py`, `docker-compose.yml`.
- Pruebas: token incorrecto devuelve 401 y token válido 200.

### H09 - 401 recurrentes de workers

- STRIDE/CWE: Suplantación, Denegación de servicio / CWE-287.
- Causa raíz: desincronización de variables, nombres de ruta y tratamiento del token interno.
- Solución: mismo `WORKER_TOKEN`, encabezado `X-Internal-Token` con comparación constante, rutas internas homogéneas, Nginx bloquea `/api/internal/` con 403 y los workers llaman directamente por la red Docker.
- Archivos: `backend/app/rutas_internas.py`, `backend/app/rutas_alertas.py`, `backend/app/rutas_registro.py`, `worker/src/*.cpp`, `frontend/nginx.conf`.
- El worker solo precomprueba la documentación; no activa profesionales. La aprobación final requiere administrador.
- Integración: `/api/internal/alertas/evaluar` y el endpoint de validación devolvieron HTTP 200; acceso externo devolvió 403; el profesional quedó `pendiente`.

## SonarQube

### 18 incidencias de Vue

- 7 `Web:InputWithoutLabelCheck`: se agregaron `label for`, IDs asociados o etiquetas accesibles en Admin, Alertas, Directorio, Panel y Wearables.
- 10 `javascript:S9011`: todos los botones revisados tienen `type="button"` o `type="submit"` explícito.
- 1 `javascript:S9383`: `ConsultasView.vue` usa `Promise.allSettled` y maneja el rechazo en la interfaz.
- Archivos: `frontend/src/App.vue` y las vistas Admin, Alertas, Consultas, Creditos, Directorio, Ingresar, Panel, Registro, Referidos y Wearables.

## Hallazgos adicionales críticos/altos corregidos

| Clasificación | CWE | Corrección |
|---|---:|---|
| Manipulación, Suplantación | CWE-89 | Login con SQL parametrizado; se eliminó interpolación de correo y hash. |
| Elevación de privilegios, Divulgación | CWE-639 / CWE-862 | Lectura y actualización del perfil limitadas a la propia cuenta; solo se permite editar `nombre`. |
| Elevación de privilegios | CWE-266 | Registro público limitado a roles con `registro_publico=true`; `admin` rechazado. |
| Suplantación, Divulgación | CWE-321 / CWE-798 | `SECRET_KEY` obligatorio, largo y sin valores predeterminados conocidos. |
| Manipulación, Elevación de privilegios | CWE-22 | Nombre interno aleatorio, validación real estructural PNG/JPEG y ruta resuelta dentro de uploads. |
| Divulgación | CWE-918 | Se eliminó la URL controlada por usuario y se restringieron redirects/destinos del cliente externo. |
| Manipulación | CWE-79 | Eliminado todo `v-html`; Vue usa interpolación escapada. |
| Divulgación | CWE-916 / CWE-327 | PBKDF/scrypt de Werkzeug; MD5 heredado ya no autentica; seed explícito rota cuentas. |
| Elevación de privilegios | CWE-78 | Eliminados `system()`, `strcpy()` y `sprintf()` del worker. |
| Protección de memoria | CWE-121 / CWE-693 | Worker C++ compilado PIE, stack protector, fortify, RELRO y now. |
| Divulgación | CWE-209 | Errores 500 genéricos; detalle solo en logs. |

## Privacidad y consentimiento

Las métricas clínicas siguen limitadas por propiedad de consulta y consentimiento explícito `metricas`. Las notificaciones al profesional solo se envían con consentimiento `alertas`; los correos no incluyen valores clínicos ni notas extensas.

## Archivos de prueba

- `backend/tests/conftest.py`
- `backend/tests/test_security_remediation.py`
- `mock-api/tests/test_bearer_token.py`

## Resultados de validación

- `pytest backend/tests mock-api/tests -q`: **12 passed**.
- `npm run build`: correcto, 38 módulos transformados.
- `docker compose config -q`: correcto.
- Construcción Docker: backend, seed, mock-api, worker, worker-alertas y web correctas.
- `nginx -t`: sintaxis correcta.
- Integración real: HTTPS 200, HTTP redirect 301, HSTS presente, cookie `Secure/HttpOnly/SameSite=Lax`.
- CSRF real: login sin token 403 y login con token 200.
- Rutas internas: workers 200; acceso externo 403.
- Worker: prevalidación interna 200 manteniendo el estado de la cuenta como `pendiente`.
- Se eliminaron los contenedores de prueba con `docker compose down`; no se hizo commit.

## Propuesta de commit único

```text
fix(security): remediate HealthSync audit H01-H09 and Sonar findings

- enforce authenticated, server-revocable sessions and global CSRF
- move login throttling and session state to MySQL
- require strong secrets and opt-in seed execution with password rotation
- enable TLS, secure cookies, strict CSP and non-root containers
- align internal worker routes and validate shared tokens
- fix IDOR, SQL injection, upload traversal, SSRF, XSS and password hashing
- resolve Vue accessibility/button and promise reliability findings
- add security tests for CSRF, replay, throttling, seed and mock authentication

Closes: H01 H02 H03 H04 H05 H06 H07 H08 H09
Sonar: 18 reliability findings
```
