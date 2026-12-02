# Documentos de cobro y pagos SaaS

Los valores monetarios se almacenan en unidades menores enteras. Los reportes de MRR normalizan los ciclos con Decimal y mantienen moneda separada. Los documentos PDF son comprobantes internos. Los registros de ventas del salón y la facturación fiscal FEL corresponden a otra fase.

El descuento y el impuesto se registran como importes exactos. Un documento en borrador requiere emisión. Los correlativos aumentan de forma transaccional. Solo se permite un documento vigente por período y contrato. Los pagos tienen referencias únicas por tenant y método.

Un pago registrado permanece pendiente hasta la confirmación. Los pagos parciales actualizan saldos. La confirmación del último importe de un cobro de renovación extiende el período una vez. Se puede reintentar una confirmación sin extender de nuevo. Una anulación o devolución recalcula el saldo. Una devolución posterior conserva el historial de la renovación aplicada y requiere conciliación administrativa.

Los comprobantes de transferencia admiten PDF, JPEG y PNG hasta 2 MB. Los adjuntos son privados. Mantén la referencia del procesador como dato de identificación de pagos con tarjeta manual.

La API sirve PDF en las rutas de documentos y comprobantes. Los reportes de plataforma permiten exportar CSV, XLSX y PDF. Las muestras comerciales aparecen en un conjunto de reportes separado. El cobrado neto refleja devoluciones en el período del pago original.

