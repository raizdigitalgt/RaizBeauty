# Configuración SMTP

Autoriza el nombre del proveedor en `backend/.env` con `SMTP_ALLOWED_HOSTS`, separado por comas si hay más de uno. Reinicia el backend y el worker. Desde **Superadmin → Configuración → Correo SMTP**, registra servidor, puerto, cifrado, usuario, credencial, remitente, dirección de respuesta y tiempo de espera. Guarda y usa **Enviar prueba** con un correo autorizado.

El backend permite únicamente los proveedores listados y valida todas las direcciones resueltas. La conexión se fija a una dirección pública validada y TLS conserva el nombre del proveedor para verificar su certificado. El modo sin cifrado se limita al desarrollo sin credenciales. Las credenciales se cifran con Fernet y una clave derivada de `SECRET_KEY`. Las respuestas exponen solo si hay una contraseña guardada.

La configuración de base de datos toma precedencia sobre las variables SMTP heredadas. Un registro deshabilitado desactiva ese transporte. La prueba está limitada por actor y devuelve resultados sanitizados. Si falta SMTP o falla el envío de la invitación del propietario, el Superadmin puede entregar el enlace manual.

SMTP se verificó mediante simulaciones. El ensayo con el proveedor, sus credenciales y su DNS corresponde al entorno donde se despliegue.

Para registrar un proveedor real, copia de su panel el nombre de servidor, puerto, método de cifrado, credencial y remitente verificado. Los puertos habituales son 587 con STARTTLS y 465 con SSL/TLS. Al habilitar SMTP, reinicia el backend y el worker si cambiaste `SMTP_ALLOWED_HOSTS` o la clave de aplicación. Envía una prueba controlada y revisa el buzón elegido, y después abre **Historial de envíos** para consultar el resultado o reencolar una entrega agotada con el permiso de prueba SMTP.

Los correos comerciales y de soporte se guardan en cola como eventos sin tokens. Los recordatorios, los cambios de suscripción, los pagos y los tickets tienen una clave de deduplicación por destinatario. En caso de fallo el historial emite un código sanitizado. Las invitaciones y la recuperación siguen usando un enlace de un solo uso en memoria y el flujo de envío de autenticación. Sin SMTP, el Superadmin puede compartir manualmente la invitación del propietario.

