# Seguridad

Los cobros de salón se calculan en el servidor mediante enteros y usan permisos, alcance comercial, sucursal, versión e idempotencia. La referencia de un pago manual no contiene datos completos de tarjeta. Los comprobantes adjuntos se sirven desde almacenamiento privado con autorización.

El portal de citas usa DTO públicos con menos datos que las respuestas internas, una credencial en el encabezado al gestionar una cita, hash de credenciales en SQLite y control persistente de frecuencia. El código de reservación solo sirve como referencia. La selección de recursos, el precio, la duración y los conflictos se resuelven en el backend dentro de la transacción de confirmación.

El JWT dura cinco minutos y se valida con emisor y audiencia. La sesión persistida vence en catorce días y se verifica en cada operación autenticada. El refresh se almacena como digest HMAC, se rota en cada uso y revoca la sesión cuando se reutiliza un valor anterior. Las cookies son HttpOnly y SameSite=Lax, y se marcan Secure en producción.

Las operaciones con cambios requieren el origen configurado y `X-Raiz-Request: 1`. CORS permite ese origen. Usa HTTPS y publica el proxy de frontend como único punto de entrada de navegador. Configura los proxies de confianza del backend de acuerdo con el despliegue para que los límites por origen usen la dirección efectiva.

Argon2id protege contraseñas. Los límites de recuperación e inicio de sesión se comparten mediante la base de datos. TOTP usa secretos cifrados, ventanas de tiempo acotadas y registro del último intervalo aceptado. Los códigos de respaldo se almacenan como digest y se consumen una sola vez. En producción el superadministrador debe completar TOTP antes de entrar al área de plataforma.

Restablecimiento, verificación e invitaciones usan valores aleatorios de un solo uso. El enlace conserva el valor en el fragmento URL para evitar enviarlo en la ruta HTTP. Las invitaciones manuales de propietarios almacenan un digest HMAC y exponen el enlace solo en la respuesta de generación. La API de consulta devuelve fechas y estados. La aceptación vuelve a comprobar vigencia, revocación, tenant, membresía y rol. La vigencia de nuevos enlaces se configura con `INVITATION_TTL_HOURS`.

El envío por correo usa SMTP con STARTTLS cuando se configura. El flujo manual de propietarios funciona con HTTPS aunque falte SMTP. En desarrollo, el buzón local ignorado por Git conserva su uso para los flujos previos de cuenta e invitaciones del salón.

La auditoría registra resultados, identidades, ámbitos y referencias. La dirección de origen se guarda como digest HMAC. Los metadatos son explícitos y las rutas administrativas exponen lectura. Las claves de firma, cifrado y digest se derivan con ámbitos distintos. Protege y respalda la clave raíz fuera de Git. Su rotación requiere un procedimiento para sesiones y doble factor.

SMTP se ejecuta de forma sincrónica en los flujos de invitación. Una respuesta negativa del servidor de correo impide confirmar el alta. Un fallo entre la aceptación SMTP y el commit puede dejar un enlace inutilizable. La Fase 2 debe resolver esta ventana con una cola de salida transaccional y reintentos.

Para operar a escala quedan por establecer la retención de auditoría y tokens, el proceso de respaldo y recuperación, el manejo de bloqueo concurrente en PostgreSQL y los límites en el proxy para tráfico público.

