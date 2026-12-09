# Kardex

Cada movimiento registra sucursal, almacén, producto, lote, actor, cantidad firmada, costo firmado, saldos posteriores, moneda, fecha y origen. La clave natural del evento rearma la identidad de origen, línea, almacén, artículo y lote.

Consulta por sucursal, almacén, producto, movimiento y rango de fechas. La exportación CSV usa `POST /api/v1/tenant/inventory/reports/kardex.csv`, permiso de reportes y exportación avanzada. La descarga registra auditoría.
