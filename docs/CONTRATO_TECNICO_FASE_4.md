# Contrato técnico de la Fase 4

| Entidad propuesta | Datos y relaciones |
| --- | --- |
| Cita | Tenant, sucursal, cliente de mismo alcance, estado, inicio y fin UTC, zona local original, moneda y revisión de políticas |
| Paso de cita | Posición, servicio, variante y paquete opcionales, especialista, sucursal, duración efectiva, preparación y limpieza |
| Complemento histórico | Paso, catálogo original, nombre copiado, cantidad, precio en unidades menores y minutos |
| Ocupación | Paso, recurso, unidades, intervalo UTC y vigencia de la retención |
| Solicitud idempotente | Tenant, actor o canal público, operación, clave, huella de parámetros y respuesta original |
| Historial de cita | Evento, estado anterior y nuevo, actor, motivo operacional, fecha UTC y referencia de auditoría |

Una cita guarda instantáneas de nombres, tipo de precio, importes menores, moneda, duración, variante, complementos y recursos antes de confirmar. Una modificación futura al catálogo no cambia esos datos. Guarda precio estimado y precio acordado por separado. La reprogramación conserva historial, toma un nuevo conjunto de ocupaciones y libera el anterior de forma atómica.

Estados iniciales propuestos: borrador, retención temporal, pendiente, confirmada, cancelada, completada y ausente. El diseño final debe definir las transiciones y la caducidad de retenciones. Para solicitudes públicas, usa campos explícitos y conserva el alcance de estado del negocio, publicación, entitlements y consentimiento. Reutiliza el selector de clientes para el panel interno, el cálculo versionable, las ventanas de disponibilidad y el control de capacidad. [Concurrencia](CONCURRENCIA_RESERVACIONES.md)
