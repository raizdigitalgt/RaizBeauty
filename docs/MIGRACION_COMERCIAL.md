# Migración comercial desde la Fase 1

Las migraciones `0004` y `0005` continúan la revisión `0003`. Se agregan entidades comerciales, cobros, comunicaciones, soporte, respaldos, automatizaciones y enlaces de activación de plataforma. Las notificaciones existentes adquieren valores predeterminados para los campos nuevos.

1. Respalda la base SQLite existente de forma consistente.
2. Aplica `python -m alembic upgrade head` desde `backend`.
3. Ejecuta `python -m app.cli seed` para cargar permisos, catálogo y plantillas. El comando es idempotente.
4. Abre **Negocios** y filtra por **Sin asignar** para revisar los negocios heredados.
5. Asigna versiones de plan solo después de confirmar condiciones con cada negocio. La API comprueba capacidad antes de aplicar el contrato.

La actualización conserva negocios, usuarios, sucursales, invitaciones y auditoría. Una base previa sigue sin suscripciones ni documentos por cobrar hasta que se asignen expresamente. `python -m app.cli demo` agrega datos ficticios exclusivamente a Bella Studio y Glamour Nails cuando fueron creados como demo. Esos datos se excluyen de los reportes comerciales ordinarios.

