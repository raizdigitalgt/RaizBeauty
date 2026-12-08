# Comisiones y liquidaciones

Las reglas se conservan en el snapshot de la línea. El precio aprobado y la distribución del paquete alimentan la base de comisión. Las devoluciones agregan un ajuste separado de la liquidación original.

Los estados por especialista separan saldo anterior, comisiones, ajustes, propinas y pagos de liquidaciones. La vista personal resuelve el especialista por membresía. [Estados de cuenta](ESTADOS_CUENTA.md)

Cada línea conserva su especialista, regla histórica, base e importe. La prioridad mantiene la convención operativa previa. Las reglas por especialista y servicio preceden a las reglas por especialista, por servicio y generales. Se reconocen comisiones cuando se paga la venta por completo.

La liquidación vuelve a verificar el conjunto al confirmarse. Si otra liquidación ya aplicó una comisión, la operación se rechaza. Una devolución genera un ajuste compensatorio proporcional que conserva la comisión original.
