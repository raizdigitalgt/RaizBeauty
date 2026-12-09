
# Matriz de pruebas de inventario

| Escenario | Verificación automatizada |
| --- | --- |
| Apertura por sucursal y reintento | Borrador sin movimientos, confirmación versionada y repetición con la misma clave |
| Recepción parcial | Identidad de la factura, saldo de la orden y costo adicional conservado |
| Valorización | Redondeo en dos etapas de una transferencia, salida de entrega y devolución al costo histórico |
| Pagos a proveedores | Cuotas, límite de saldo, crédito de proveedor y efectivo de caja |
| Reserva y entrega | Reserva disponible, entrega única y abono sin segundo descuento |
| Compra y devolución al proveedor | Salida por recepción, referencia de crédito y rechazo de crédito duplicado |
| Cita con variante y complemento | Receta archivada al completar, cantidad real aprobada y reintento idempotente |
| Servicio directo del POS | Realización pendiente con stock insuficiente, recepción posterior, consumo a costo real y cobro sin salida duplicada |
| Lote vencido y concurrencia | Bloqueo de entrega vencida y dos solicitudes concurrentes por la última unidad |
| Conteo y traslado | Revisión independiente, recepción parcial y traslado a cuarentena |
| Recepción de compra concurrente | Clientes independientes, una entrada y un documento por pagar |
| Pagos concurrentes a proveedor | Un pago aplicado y saldo verificable tras competir por el remanente |
| Reserva contra despacho | Una única operación conserva la última unidad como reserva o tránsito |
| Devoluciones físicas concurrentes | Una reposición y costo histórico conservado |
| Tenant, rol y plan | Negociación de alcance por sucursal, rechazo de recepción y restricción en Básico |
| Avisos persistentes | Vencimiento de reservas, avisos de lotes vencidos y mínimo con deduplicación |
| Catálogo de proveedor y filtros | Fecha de cotización obligatoria, presentación única y consulta de Kardex por fecha local |
| Reposición sugerida | Descuenta la cantidad aprobada pendiente y la reserva de stock afecta la disponibilidad |
| Comprobantes de compra | Archivo válido privado, indicador en el evento y rechazo de otro tenant |
| Demo | Dos ejecuciones y 25 artículos de inventario en Bella Studio |
| Navegador | Catálogo, borrador, apertura, existencias y Kardex en escritorio y móvil |
| Respaldos | Restauración cifrada y comprobaciones de integridad y claves foráneas |

Los resultados y el alcance de certificación figuran en [Entrega de la Fase 6](FASE_6_ENTREGA.md).

## Cobertura de concurrencia

| Carrera solicitada | Estado |
| --- | --- |
| Dos ventas por la última unidad | Verificada con dos conexiones. Se conserva una salida y el stock elegible termina en cero. |
| Dos servicios por el mismo material | Pendiente de ejecutar simultáneamente. El consumo insuficiente y su resolución sí se prueban. |
| Dos recepciones iguales | Verificada con dos conexiones. Se conserva una recepción y una obligación. |
| Transferencia contra venta | Pendiente con entrega directa. Se verificó despacho contra reserva de venta sobre la última unidad. |
| Reserva contra salida | Verificada con despacho concurrente. |
| Dos devoluciones por las mismas unidades | Verificada con dos conexiones. Se recupera una unidad y el costo histórico una vez. |
| Ajuste contra movimiento de venta | Pendiente de prueba simultánea. |
| Dos revisiones del mismo conteo | Pendiente de prueba simultánea. |
| Dos pagos al mismo proveedor | Verificada con dos conexiones. Se aplica un pago sin sobregirar la obligación. |
| Dos operaciones por un correlativo de inventario | Pendiente. Los documentos de inventario se identifican por UUID y versión. |
| Worker reprocesa realización | El paso y el consumo registran una sola operación. El worker actual procesa vencimientos y alertas. |
| Entrega con la misma clave | Verificada mediante reintento con resultado idéntico y una sola salida. |

## Cobertura del navegador

El recorrido de inventario cubre alta de almacén y unidad, vínculo de un producto del POS, borrador y confirmación de apertura, consulta de existencias y Kardex, y consulta en viewport móvil. El segundo recorrido verifica que recepción del salón recibe una respuesta 403 y carece de enlace de inventario. Compras, devoluciones, pagos, consumos, lotes, transferencias y conteos cuentan con pruebas del backend indicadas arriba. Sus recorridos completos desde pantalla quedan pendientes.

## Trazabilidad del cierre 6.1

| Funcionalidad | Endpoint | Interfaz | Permiso | Verificación |
| --- | --- | --- | --- | --- |
| Conteo ciego | `counts`, `counts/{id}/readings`, `counts/{id}/confirm` | Transferencias y conteos | `inventory.count`, `inventory.adjust` | Captura sin valores teóricos, venta posterior, revisión independiente y doble aprobación concurrente |
| Tolerancia de conteo | `counts/policy` | API de configuración | `inventory.configure` | Bloqueo sin evidencia para diferencias sobre tolerancia |
| Corte histórico y valoración | `reports/historical` | Inventario → Reportes | `inventory.reports` | Reconstrucción del saldo anterior a una salida y costo promedio |
| Consolidación | `reports/historical` con varias sucursales | Comparación en Reportes | `financial_reports.consolidated` | Total monetario por moneda, filtros de sucursal, rol limitado |
| Exportaciones | `reports/historical/{format}`, `reports/kardex/{format}`, rentabilidad y estado de proveedor | Descarga desde reportes | `financial_reports.export_advanced` | XLSX numérico y filtro, contenido PDF y CSV, descarga en navegador |
| Rentabilidad | `reports/profitability` | Reportes y Finanzas | `inventory.reports`, `finance.view` | Costo pendiente antes de entregar, margen real posterior, corte histórico reproducible |
| Estado de proveedores | `reports/supplier-statement`, `payables/{id}/history` | Cuentas por pagar | `inventory.pay` | Factura y pago antes y después del corte |
| Transferencia aprobada | `transfers/{id}/status/{acción}` | Solicitar y aprobar antes del despacho | `inventory.transfer`, `inventory.adjust` | Bloqueo de despacho prematuro y revisión independiente versionada |
| Origen de Kardex | `kardex/{id}/origin` | Kardex e historial | `inventory.view` y permiso aplicable al origen | Origen y salida conservados de una transferencia |
| Flujos restantes | Matriz de Fase 6 y criterios de cierre | Según flujo | Según flujo | Pendientes casos de servicios simultáneos, ajustes contra ventas y reprocesos del worker; recorrido de exportaciones y conteo ciego agregado |

El reporte histórico se verificó en el navegador en el recorrido de apertura. La prueba descarga un XLSX y luego captura un conteo sin consultar la cantidad esperada. Las interfaces de compras, crédito, cobro y transferencia cuentan con cobertura por API; sus nuevos recorridos completos en navegador siguen pendientes.
