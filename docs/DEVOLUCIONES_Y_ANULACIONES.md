# Devoluciones y anulaciones

Las devoluciones nuevas reservan las propinas, agotan primero los pagos confirmados y luego aplican las asignaciones de anticipo en orden de fecha e identificador. Cada tramo guarda el origen y resta de su capacidad para devoluciones posteriores. Los fondos devueltos desde una venta no vuelven al saldo disponible del anticipo. Liberar un tramo mediante una corrección autorizada vuelve a ponerlo a disposición sin crear un egreso.

Las devoluciones históricas con origen desconocido quedan visibles en el diagnóstico. La migración no atribuye fuentes antiguas y el POS bloquea nuevas devoluciones sobre anticipos de una venta con devoluciones históricas sin desglose.

Una cuenta sin importes recibidos se puede anular con autorización y motivo. Una venta pagada admite devoluciones por cantidades sin superar el importe de la línea ni el total efectivamente disponible. Las devoluciones conservan la venta y generan comprobante, movimiento de efectivo cuando corresponde y reversión de comisiones. Los métodos electrónicos registran una devolución realizada manualmente.
