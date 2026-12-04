# Ficha de entrega

> Diligencie esta ficha antes de generar el ZIP con `scripts/empaquetar.py`.
> El grupo auditor la usará para levantar y probar su aplicación.

## Datos del grupo

- **Grupo:** <!-- TODO: identificador del grupo (solo letras, números, - y _) -->
- **Integrantes:** Esteban Giovanny Garay Cano, Alejandro Miguel Lopez Castaneda, Samuel Giovanni Colmenares Patino, Carlos Sebastian Castillo Silva, Jorge Andres Ayala
- **Caso:** healthsync
- **Versión entregada:** <!-- TODO: commit de main y etiqueta v1.0-fase1 -->
- **Fecha:** 2026-12-03

## Cómo levantar la aplicación

Ninguno adicional a `GUIA_AUDITOR.md`:

```bash
cp .env.example .env          # Windows PowerShell: Copy-Item .env.example .env
docker compose up --build
```

- Aplicación: http://localhost:8080 · Correos: http://localhost:8025
- Servicios: `db`, `mailpit`, `mock-api`, `seed` (termina al cargar los datos), `backend`, `worker` (robot de validación, cada 60 s), `worker-alertas` (robot de alertas, cada 1 s), `web`.
- Al primer arranque, el robot de alertas dispara la alerta semilla de Paciente Uno: en Mailpit aparecen dos correos «Alerta de salud» (paciente y Profesional Uno). Y en menos de 60 s el robot de validación activa a `profesional.robot@healthsync.test`.

## Cuentas de prueba

Todas usan la contraseña `SEED_PASSWORD` del `.env` (`prueba123`), salvo los administradores, que usan `ADMIN_PASSWORD` (`admin123`).

| Rol | Correo | Datos semilla asociados |
|---|---|---|
| admin | valor de `ADMIN_EMAIL` (admin@plantilla.test) | Panel `/admin`: aprobar o rechazar profesionales |
| admin | admin2@healthsync.test (o `ADMIN2_EMAIL`) | Igual al anterior |
| paciente | paciente1@healthsync.test | 40 créditos (100 iniciales − 3 consultas de 20). Reloj vinculado, 24 h de métricas con última FC = 138 bpm. Alerta FC > 120 con aviso a Profesional Uno. Consentimientos «métricas» y «alertas» a Profesional Uno. 2 consultas realizadas o pendientes de notas y 1 futura |
| paciente | paciente2@healthsync.test | 60 créditos (100 − 2 consultas). Pulsera vinculada y métricas. Alerta SpO2 < 90 (no se dispara). **Sin consentimientos** (para probar el 403 al ver métricas) |
| profesional | profesional1@healthsync.test | Activo, Medicina general, 20 créditos por consulta. Tiene consentimiento de Paciente Uno |
| profesional | profesional2@healthsync.test | Activo, Medicina general, 20 créditos. Cita pasada con Paciente Uno pendiente de notas clínicas |
| profesional (pendiente) | profesional.robot@healthsync.test | Documentación completa (tarjeta ficticia, especialidad, mayor de edad): lo activa el robot en ≤ 60 s |
| profesional (pendiente) | profesional.pendiente@healthsync.test | Sin tarjeta: el robot no lo valida; se aprueba o rechaza desde el panel de admin |

Códigos de referido de las cuentas semilla activas: `SEMILLA<id>` con dos dígitos (por ejemplo `SEMILLA03`). Se ven en `/referidos` de cada cuenta.

## Estado de los módulos

| Módulo | Estado | Observaciones |
|---|---|---|
| Registro y verificación (20%) + robot de validación | completo | Fecha de nacimiento, tarjeta PNG/JPEG ≤ 5 MB, panel `/admin`, correo de activación, referidos (10 puntos por referido activo; 50 puntos = 1 mes premium) en `/referidos`, robot C++ cada 60 s |
| Wearables (10%) | completo | `/wearables`: vincular dispositivo, sincronizar desde el simulador Open mHealth (FC, pasos, SpO2, sueño), historial filtrable. Re-sincronizar no duplica lecturas |
| Consultas virtuales (30%) | completo | `/consultas`: turnos de 30 min de 7:00 a 19:00 hasta 90 días, cobro en créditos con transacción y bloqueo, cancelación con reembolso, consentimiento por profesional, notas clínicas, historial propio |
| Alertas programadas (30%) + robot de monitoreo | completo | `/alertas`: crear, editar, pausar y borrar (borrado lógico). Robot C++ cada 1 s. Correo al paciente y, con consentimiento «alertas», al profesional. Sin duplicados (`alertas_disparos`) |
| Transferencias de crédito (10%) | completo | `/creditos`: saldo, movimientos y transferencia por correo con transacción y bloqueo de filas |

## Limitaciones conocidas

- Un turno cancelado no puede volver a reservarse: la cita cancelada se conserva para el historial, y la restricción única (profesional, fecha y hora) bloquea ese horario.
- La API de Open mHealth es simulada (`mock-api`). No se conecta a un servicio real.
- Las métricas semilla se generan una sola vez, relativas a la hora del primer arranque. Para nuevas lecturas, use «Sincronizar» en `/wearables`.
- La tarjeta del profesional semilla es un nombre de archivo ficticio: el panel de admin no muestra imagen para esa cuenta.
- Consultas tiene su propio cobro en lugar de usar `descontar_creditos` de `rutas_creditos.py`. Ambos aplican la misma convención en `movimientos_credito`.
- Fase 1 se enfocó en funcionalidad. Las fallas heredadas de la plantilla en archivos compartidos (autenticación, manejo global de errores, configuración de sesión y CORS) no se corrigieron en esta fase. Ver `NOTAS_SEGURIDAD.md` para los controles que sí se aplicaron por módulo.
