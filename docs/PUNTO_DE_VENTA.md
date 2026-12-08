# Punto de venta

Abre una cuenta del POS para aplicar un descuento fijo o porcentual, global o por línea. La cuenta muestra el precio original, el descuento y el precio final. Para superar el límite, solicita aprobación con el mismo importe y motivo. [Autorizaciones financieras](AUTORIZACIONES_FINANCIERAS.md)

`/app/pos` ofrece búsqueda de servicios y productos por sucursal, un carrito y el detalle de cobro. El servidor resuelve importes y valida disponibilidad comercial del catálogo. En el expediente se consultan compras y, desde una cita completada, puede abrirse la cuenta correspondiente.

El catálogo comercial conserva SKU, código de barras, costo estimado, unidad, disponibilidad por sucursal y estado. Los movimientos de inventario quedan para la Fase 6.
