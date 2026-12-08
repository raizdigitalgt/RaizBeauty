# Autorizaciones financieras

En la Fase 5.2 se incorporan precios, arqueos y compensaciones al mismo mecanismo. [Autorizaciones de precio y caja](AUTORIZACIONES_PRECIO_CAJA.md)

El solicitante prepara la operación y la envía a **Autorizaciones**. El supervisor toma una decisión desde su propia sesión. La decisión exige motivo y permiso para revisar, además del permiso específico de la operación. La solicitud vence a los 30 minutos o pierde vigencia operativa cuando cambia la versión de la venta.

El servidor vincula la aprobación con el alcance, la operación, la versión, el solicitante y el hash del cuerpo normalizado. Para descuentos y devoluciones comprueba también el importe calculado al aplicar. El consumo se confirma en la misma transacción que la operación. Una solicitud pendiente puede cancelarse por su solicitante.

El flujo cubre descuentos, devoluciones, anulaciones, excepciones de crédito, vencimientos y ajustes de cuentas por cobrar. Las devoluciones y anulaciones pueden exigir aprobación desde la política del negocio. La configuración de roles de crédito complementa los permisos de revisión del rol.

La configuración de descuento usa puntos básicos. El límite efectivo de la operación aplica el tope general y el mayor tope disponible entre los roles propios del solicitante. El tope por línea se valida sobre el descuento individual. Los descuentos fijados en moneda se expresan en centavos.
