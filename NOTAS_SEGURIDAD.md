# Notas de seguridad

| Fecha | Quién | Qué cambió | Riesgo que evitaba | Alternativa descartada |
|---|---|---|---|---|
| 2026-12-02 | Alejandro | Consultas: la identidad del paciente y del profesional sale de la sesión; el costo lo fija el servidor desde `perfiles_profesionales` | Suplantación y manipulación del precio desde el cliente (STRIDE: S, T) | Recibir `paciente_id` o `costo` en el cuerpo de la petición |
| 2026-12-02 | Alejandro | Consultas: cobro en una transacción con `SELECT ... FOR UPDATE` sobre la cuenta y movimiento en `movimientos_credito` | Doble gasto con reservas simultáneas y saldo negativo; trazabilidad del cobro (no repudio) | Validar el saldo y descontar en dos pasos sin bloqueo |
| 2026-12-02 | Alejandro | Consultas: cada consulta solo la ven y modifican sus participantes; si no participa, 404 | IDOR / control de acceso roto (OWASP A01) | Responder 403, que confirma que el id existe |
| 2026-12-02 | Alejandro | Métricas del paciente solo para el profesional de una consulta no cancelada y con consentimiento `metricas` vigente; el paciente puede revocarlo | Exposición de datos de salud sin consentimiento (STRIDE: I) | Dar acceso a cualquier profesional activo |
| 2026-12-02 | Alejandro | Consentimiento solo hacia profesionales con los que el paciente tiene consulta | Otorgar permisos a cuentas arbitrarias | Permitir cualquier `profesional_id` |
| 2026-12-02 | Alejandro | `/api/directorio` parametrizado (con escape de `%` y `_`), solo profesionales activos y máximo 100 resultados | Inyección SQL (A03) y exposición de nombres de pacientes y administradores | Filtrar caracteres especiales en el término |
| 2026-12-02 | Alejandro | `DirectorioView.vue` sin `v-html` | XSS reflejado con el término de búsqueda y almacenado con el nombre de la cuenta | Sanitizar el HTML en el cliente |
| 2026-12-02 | Alejandro | Errores de BD del módulo: rollback, log y mensaje genérico sin traza | Divulgación de información técnica (A05) | Dejar el manejador global, que devuelve el traceback |
