# Plantillas de correo

El catálogo inicial contiene 15 plantillas. Una edición crea una versión inmutable. El editor permite consultar una vista previa para validar asunto y cuerpo antes de publicar otro cambio.

La acción **Enviar prueba** envía la versión vigente a través de SMTP configurado en el panel. Usa datos y enlaces ficticios y comparte el límite de envíos de prueba del servidor. El estado indica si el servidor aceptó el mensaje.

Usa variables explícitas como `{{negocio}}`, `{{usuario}}`, `{{plan}}`, `{{monto}}`, `{{moneda}}`, `{{vencimiento}}`, `{{enlace_invitacion}}`, `{{enlace_recuperacion}}`, `{{comprobante}}` y `{{contacto}}`. El renderizador sustituye nombres y escapa el contenido en el correo HTML. Las plantillas de activación y de recuperación conservan el enlace en el cuerpo.

Los enlaces de un solo uso se generan en memoria y permanecen como digest en la base. El correo en cola contiene comunicaciones comerciales y evita almacenar enlaces de autenticación. El histórico muestra estado y operación.

Las plantillas de invitaciones, recuperación, verificación y vencimientos están conectadas a sus flujos. El catálogo también mantiene plantillas para otros eventos comerciales y de soporte cuya automatización puede ampliarse.

