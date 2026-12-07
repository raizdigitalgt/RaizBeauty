# Anticipos de citas

El registro acepta una clave idempotente para reintentos. Las devoluciones manuales autorizadas se registran mediante `refund`, reducen el anticipo recibido disponible y conservan el historial. La Fase 5 deberá mantener la unicidad de la aplicación de cada anticipo.

El negocio puede requerir un monto fijo, un porcentaje en puntos básicos o la configuración del servicio. El cálculo opera en unidades monetarias menores. El registro incluye método manual, importe y, por API, comprobante opcional. La descarga exige acceso a la cita y permisos de anticipos. Cada comprobante usa la validación y cuota de archivos privados del negocio.

El anticipo queda en revisión hasta que un usuario autorizado lo confirma o rechaza. Una cita pendiente de anticipo exige cubrir el monto requerido para confirmarla. Cancelar una cita deja los anticipos confirmados en REFUND_REQUIRED para revisión administrativa. La operación no genera movimientos de caja.
