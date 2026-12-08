# Dashboard financiero

Abre Finanzas, selecciona una sucursal y el período. El resumen de jornada toma el último día del período. La consolidación muestra las sucursales autorizadas en filas distintas y conserva la moneda.

La fecha de emisión de la venta, la confirmación del pago y la fecha del movimiento de caja son fechas operativas distintas. Los límites del período corresponden al día local de la sucursal. La comparación usa los días inmediatamente anteriores por la misma duración.

- Las ventas brutas incluyen el descuento. Las netas lo descuentan. Las devoluciones se muestran en su propia fecha.
- Los cobros entran al confirmarse. Un anticipo se cuenta al recibirse. Su aplicación reduce la deuda de la venta sin crear otro cobro.
- Los gastos e ingresos compensados se reflejan en la fecha de la reversión.
- Las transferencias internas quedan fuera de las entradas y salidas consolidadas. Los movimientos de cada caja siguen disponibles en su sesión.
- El margen estimado usa los costos históricos de las líneas y las comisiones registradas. El resultado operativo estimado suma otros ingresos y resta gastos. Son indicadores internos de gestión.

El filtro de especialista usa las líneas del especialista para ventas y devoluciones. Los cobros se muestran a nivel de la cuenta asociada. El filtro de método identifica las ventas asociadas a ese método y muestra solamente sus cobros confirmados. Los métodos de una venta combinada no reparten automáticamente el valor de sus líneas.

`GET /tenant/finance/dashboard` admite `start`, `end`, `branch_id`, `specialist_id`, `payment_method`, `daily` y `format`. Las secciones sensibles requieren el permiso y el entitlement correspondientes.
