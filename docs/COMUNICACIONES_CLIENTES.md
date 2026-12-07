# Comunicaciones de clientes

Las operaciones de la cita generan mensajes en una cola persistente. En las políticas del salón, abre Plantillas de citas para personalizar asunto y cuerpo. Los recordatorios requieren consentimiento de tipo REMINDERS y un correo disponible. Los tenants de demostración quedan excluidos de la entrega.

El worker arrienda mensajes, transmite fuera de la transacción y registra intentos con códigos sanitizados. PENDING indica encolado, SENDING indica procesamiento y SENT indica aceptación por SMTP. El contenido queda cifrado durante la espera y se borra en estados terminales. Los correos usan el código de referencia y no contienen credenciales de gestión.

Los mensajes vencidos se descartan. Se conserva un identificador de mensaje estable en los reintentos. Una caída después de la aceptación SMTP aún puede provocar un reintento. Para restaurar backups, deja el worker detenido hasta reconciliar lo que se envió desde la fecha de corte.
