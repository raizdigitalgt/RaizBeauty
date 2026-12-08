# Antigüedad de cuentas por cobrar

En **Cuentas por cobrar**, selecciona la fecha de corte. Cada cuenta usa la zona horaria de su sucursal. Los rangos iniciales son por vencer, 1–30, 31–60, 61–90, más de 90 días y sin vencimiento. Una cuenta que vence el día del corte sigue vigente.

El saldo se reconstruye a partir de la emisión, los pagos confirmados, los anticipos aplicados y los ajustes. Los cambios de vencimiento se leen del historial de auditoría. Una anulación registrada a partir del corte deja el saldo previo reproducible. La devolución de una venta ya pagada se muestra como salida por separado y conserva el saldo de la deuda liquidada.

La API permite filtrar por sucursal, cliente, fecha de emisión, vencimiento, rango de saldo y antigüedad. `start` acota el indicador de abonos y `cut` determina el saldo. CSV, Excel y PDF requieren permisos de exportación según el formato.
