# Cómo trabajamos en equipo

## Ramas (una por módulo)
| Rama | Responsable |
|---|---|
| `main` | Siempre funcional. Solo se actualiza con Pull Request. |
| `feat/registro` | Esteban (PR #1). Las alertas de Samuel también entraron por esta rama (PR #2) |
| `feat/consultas` (fork de Alejandro) | Alejandro (PR #4) |
| `feature/wearables-catalogo-transferencias` (fork de Carlos) | Carlos (PR #3) |
| `feat/integracion` | Jorge: datos semilla, ENTREGA.md, README y entrega |

## Flujo diario
```bash
git checkout main && git pull
git checkout feat/mi-modulo && git merge main     # traer lo último
# ... trabajar, probar con docker compose up --build ...
git add . && git commit -m "feat(registro): aprobación de profesionales"
git push -u origin feat/mi-modulo
```
Luego abrir un Pull Request hacia `main` y pedir revisión a otra persona.

## Reglas
1. **Nunca** subir `.env`, llaves, contraseñas reales ni datos personales reales (ya está en `.gitignore`).
2. Antes de pedir el merge: `docker compose down -v && docker compose up --build` debe arrancar sin errores.
3. Cada quien edita sus archivos `backend/app/rutas_<modulo>.py` y sus vistas; los archivos compartidos
   (`__init__.py`, `docker-compose.yml`, `seed.py`, `database/init/*.sql`, `router/index.js`) se avisan en el grupo antes de tocarlos.
4. Tablas nuevas: solo en `database/init/02-modulos.sql` (lo coordina Jorge).
5. Anotar decisiones de seguridad en `NOTAS_SEGURIDAD.md` (qué cambió, qué riesgo evitaba, qué se descartó).
6. Repositorio **privado** (verificar en Settings → General → Danger Zone; las docentes se agregan como colaboradoras).

## Qué archivos edita cada quien (HealthSync)
| Responsable | Backend | Frontend | C++ / otros |
|---|---|---|---|
| Esteban (Registro 20%) | `rutas_registro.py`, `rutas_auth.py`, `seed_modulos.sembrar_registro` | `AdminView.vue`, `RegistroView.vue`, `IngresarView.vue` | `robot_validacion.cpp` |
| Carlos (Wearables 10% + Transferencias 10%) | `rutas_wearables.py`, `rutas_creditos.py`, `api_externa.py` | `WearablesView.vue`, `CreditosView.vue` | — |
| Alejandro (Consultas 30%) | `rutas_consultas.py` | `ConsultasView.vue`, `DirectorioView.vue` | — |
| Samuel (Alertas 30%) | `rutas_alertas.py` | `AlertasView.vue` | `robot_alertas.cpp` |
| Jorge (Integración) | `seed.py`, `config.py`, `__init__.py` | `App.vue`, `router/index.js` | `docker-compose.yml`, `ENTREGA.md`, `README.md` |

Endpoints para robots: usar `@token_worker_requerido` (en `seguridad.py`) bajo `/api/internal/<modulo>/...`.
Subida de archivos: guardar en `current_app.config["UPLOAD_DIR"]` y usar `FormData` en el frontend (`api.js` ya lo soporta).

## Estado
- Los cinco módulos están fusionados en `main` (PR #1 a #4). Integración y datos semilla: `feat/integracion` (Jorge).
- Registro y verificación (Esteban): implementado. Tras traer estos cambios, todos deben ejecutar `docker compose down -v`
  (hay columnas y tablas nuevas).
- Directorio: ahora incluye `especialidad` y `costo_consulta` de los profesionales (Alejandro puede extenderlo).
- Fase 1 es funcional. Cada módulo aplicó controles propios (ver `NOTAS_SEGURIDAD.md`), pero las fallas heredadas de la plantilla en archivos compartidos siguen pendientes para la fase 3.
