# Aislamiento multitenant

Cada negocio tiene un UUID y un slug único. La identidad del usuario es global. Una membresía activa autoriza acceso a un negocio activo y contiene las asignaciones de rol y alcance de sucursales. El usuario puede pertenecer a varios negocios y seleccionar solo los que aparecen en su cuenta.

1. El servidor valida el JWT, consulta la sesión persistida y verifica el usuario.
2. La sesión identifica el área y, para negocio, guarda el tenant y la sucursal activa.
3. La dependencia de negocio comprueba la membresía, el estado del negocio, el alcance de sucursal y el permiso de la operación.
4. La capa de datos aplica `TenantContext.query(Modelo)` y las restricciones de sucursales según corresponda.
5. Las claves foráneas compuestas comprueban el alcance de asociaciones de membresías, sucursales, sesiones, roles e invitaciones.

El encabezado opcional `X-Raiz-Workspace` permite que el servidor detecte un cambio de contexto en otra pestaña. Solo se compara con la sesión autenticada. El navegador agrupa sus consultas por contexto y limpia la caché al cambiar de negocio o cerrar sesión.

Las búsquedas, los listados, las estadísticas y la auditoría aplican filtros de contexto. Cuando se desarrollen archivos, exportaciones, trabajos y WebSockets, sus puntos de entrada deberán volver a validar el permiso y conservar el alcance en la capa de almacenamiento o ejecución.

Las operaciones de plataforma requieren un contexto independiente. Soporte tiene acceso a métricas agregadas de plataforma. Sigue pendiente el flujo de acceso excepcional de soporte con aprobación, motivo, caducidad y auditoría.

Un negocio suspendido deja de operar inmediatamente en el panel y en el portal público. El archivado conserva los datos relacionados.

