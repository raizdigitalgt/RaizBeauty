# Recordatorios de citas

El mismo worker ejecuta `sale_accounts` para recuperar citas completadas con pasos realizados y sin cuenta. Lo hace por lotes y utiliza la unicidad de la cuenta por cita. Las ventas ya confirmadas conservan sus registros financieros al reiniciar el proceso.

El worker de la Fase 4.1 encola también recordatorios de clientes con consentimiento. La cola cifrada registra intentos, vencimiento y aceptación SMTP. [Comunicaciones de clientes](COMUNICACIONES_CLIENTES.md)

El worker persistente procesa citas cada minuto. Los intervalos se configuran por negocio en `reminder_minutes` y tienen valores iniciales de 1.440 y 120. El trabajo genera notificaciones internas y utiliza la cola SMTP existente para administradores autorizados. Si el worker reinicia después de más de un umbral, procesa el aplicable más próximo.

La deduplicación combina la cita, su inicio y el umbral de recordatorio. Al restaurar, la base incluye notificaciones y claves de deduplicación del respaldo. Antes de iniciar un worker sobre una restauración aislada, se debe reconciliar cualquier entrega externa posterior a la fecha de corte. Los emails del CRM requieren una cola e identificación de contactos que respete su consentimiento de recordatorios.
