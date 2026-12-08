# Contrato técnico de la Fase 6

## Apertura de inventario

Reutilizar `products` con SKU, código de barras, unidad, categoría, venta, costo estimado, alcance por sucursal y estado. El control de stock se activará por sucursal en una fecha explícita. La apertura documentará existencias verificadas y costos de partida. Las ventas previas conservan su snapshot y quedan fuera de los ajustes de apertura.

## Orígenes y referencias

Los segmentos de anticipo, sus devoluciones, la reasignación de pagos, las correcciones de conciliación y las autorizaciones de precio son referencias financieras. El flujo de stock necesitará un registro de entrega o realización y, al devolver un producto, una confirmación separada de su condición física. Para cada componente de receta conserva la identidad de la línea o paso realizado y la versión de la receta utilizada.

La línea del POS conserva `service_id`, `step_id` para una cita, `variant_code`, complementos con cantidades, especialista, sucursal por la venta y `performed_at` cuando existe un paso realizado. Los productos conservan `product_id`, SKU, unidad y cantidad. Para líneas nuevas, la entrega y la realización directa deberán tener eventos explícitos antes de generar existencias. Los paquetes conservan su identificador, grupo y distribución por línea.

La receta futura debe admitir consumos por servicio, variante y complemento, cantidad estimada y real, unidad, conversiones y desperdicio. Los eventos históricos previos a la apertura sirven para consulta. La confirmación financiera y el abono conservan la trazabilidad de cobro. La salida de producto usa entrega y el consumo de materiales usa realización.

| Evento | Efecto futuro |
| --- | --- |
| Venta confirmada | Mantiene la referencia comercial. |
| Entrega de producto | Registra salida por línea entregada, incluso al crédito. |
| Servicio realizado | Reconoce insumos consumidos con la receta vigente al realizarlo. |
| Abono | Conserva la referencia financiera sin alterar existencias. |
| Devolución | Clasifica producto vendible, dañado, material consumido o desperdicio. |
| Anulación y ajuste | Conservan el origen y usan movimientos compensatorios si procede. |

La receta vinculará servicio base, variante y complementos con materiales, cantidades, unidades y conversiones. El costo efectivo se conservará en el movimiento y convivirá con el costo estimado histórico. La identidad del movimiento incluye tenant, sucursal, origen, identificador de origen, línea histórica, producto o material y tipo de movimiento. Los reintentos reutilizarán esa identidad.

El inventario ampliará `products` y usará las líneas de venta y devolución como referencias estables. Vincula cada movimiento futuro mediante tenant, sucursal, ID de línea o devolución y consumidor. Mantén una restricción única para aplicar cada evento una vez. Las líneas históricas de servicios pueden iniciar el consumo de insumos después de definir la política de reconocimiento. Los costos estimados actuales seguirán disponibles para comparar con costos efectivos.
