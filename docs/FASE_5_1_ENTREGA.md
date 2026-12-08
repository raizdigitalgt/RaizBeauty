# Fase 5.1 · Estabilización financiera

## Operación

- **Finanzas** presenta indicadores por sucursal, moneda, período, especialista o método de pago. Incluye un resumen de jornada y conciliación manual de transferencias, depósitos y anticipos.
- **Cuentas por cobrar** calcula saldos históricos y vencimientos mediante movimientos fechados. En el expediente del cliente se consulta el estado de cuenta y se exporta a CSV, Excel o PDF.
- **Autorizaciones** vincula operación, importe, versión, solicitante y revisor. El descuento, la excepción de crédito y el ajuste se validan en el servidor. Las devoluciones y las anulaciones pueden exigir autorización por política.
- **Caja**, **Liquidaciones** y **Mis comisiones** amplían sus consultas con historial de sesiones y estados por especialista. Los comprobantes privados se descargan por una ruta autenticada y conservan el alcance del documento de origen.

## Código y datos

| Área | Archivos principales |
| --- | --- |
| Dashboard y estados históricos | `backend/app/modules/pos/insights.py`, `receivables.py` |
| Autorizaciones y ajustes | `backend/app/modules/pos/approvals.py`, `service.py`, `checkout.py`, `schemas.py` |
| Conciliación, comprobantes y caja | `backend/app/modules/pos/reconciliation.py`, `router.py`, `finance.py`, `cash.py`, `backend/app/cli.py`, `backend/app/shared/files.py` |
| Migración y entidades | `backend/alembic/versions/0013_financial_approvals.py`, `backend/app/modules/pos/models.py` |
| Interfaz | `frontend/src/features/pos/{workspace,insights,controls}.tsx`, expediente de clientes y navegación |
| Verificación | `backend/tests/test_financial_stabilization.py`, `frontend/tests/phase-financial-stabilization.spec.ts` |

Alembic 0013 añade `financial_approvals`, `financial_attachments` y `receivable_adjustments`. La migración se verificó sobre una copia de 0012 con dos ventas. Ambas sobrevivieron y se verificó la integridad referencial. La especificación generada incluye dashboard, antigüedad, estados de cuenta, solicitudes y decisiones, ajustes, conciliación, historial de caja y comprobantes.

## Verificaciones

- Pytest aprobó 108 pruebas en la corrida integral. Ocho pruebas financieras pasaron en la corrida dirigida, que incluyó el caso adicional de compensación y transferencias de caja. La corrida integral midió 86,35 % de líneas y ramas, por encima del mínimo de 85 % y por debajo del objetivo de 90 %.
- La cobertura más baja del POS quedó en el router (54,84 %), diagnóstico (68,53 %) y caja (74,27 %). Los casos pendientes incluyen controversias de permisos por sucursal, conciliación de orígenes faltantes y combinaciones concurrentes de caja.
- Playwright aprobó 19 recorridos. El recorrido nuevo consulta una cuenta al crédito, verifica el PDF, confirma una transferencia desde Finanzas y abre POS con ancho de tablet. El recorrido de la Fase 5 conserva el cobro mixto, el comprobante y el cierre con diferencia.
- Las pruebas dirigidas verifican saldos antes de un abono confirmado, un ajuste y cambio de vencimiento autorizados, adjuntos privados WebP y PDF, liquidaciones, PDF térmico y restauración. Dos decisiones concurrentes sobre una solicitud producen una aprobación y un conflicto. Se conservan los casos previos para aplicación de anticipos, pagos, devoluciones y cierres.
- El diagnóstico de la copia migrada revisó dos ventas sin incidencias. El respaldo aislado de la prueba de ajuste conservó la autorización consumida y el importe compensado. OpenAPI generó 325 rutas y 407 operaciones.
- Verificaciones de frontend aprobadas con ESLint, TypeScript, Prettier sobre los archivos modificados y el build de Next.js. Ruff y Alembic check también pasaron.

Quedan por ejecutar recorridos Playwright dedicados a aprobación en dos sesiones, adjuntos en ajustes y devoluciones, liquidaciones de comisiones y propinas, anticipos duplicados y reportes consolidados. La concurrencia de devoluciones frente a liquidaciones, transferencias frente a cierres y reintentos después de una desconexión real requiere verificación adicional.

## Ejecución local

Desde `backend`, con el entorno virtual activo.

```powershell
python -m alembic upgrade head
python -m alembic check
python -m app.cli seed
python -m app.cli demo
python -m app.cli reconcile-finance
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Desde `frontend`, ejecuta `npm.cmd run dev`. Ingresa por `/acceso`. Los correos y los roles de Bella Studio y Glamour Nails están en el [README](../README.md).

## Límites y transición

El flujo de autorizaciones se aplica a operaciones vinculadas a una venta. Las diferencias de caja conservan el motivo y registro de cierre. Quedan pendientes su revisión separada, los cambios extraordinarios de precio y el flujo de autorización para compensaciones del libro general.

El catálogo del POS conserva búsqueda y selección. Quedan pendientes la selección completa de variantes y complementos en el carrito, y una vista unificada de todos los informes financieros. Los comprobantes PDF imprimen texto. El logotipo se muestra en la vista previa del navegador y su reproducción depende de que el archivo siga disponible.

La demostración incorpora saldos vigentes y vencidos de Bella Studio cuando su plan habilita finanzas avanzadas. Los casos especializados de autorizaciones, ajustes, adjuntos, liquidaciones y diferencias requieren los recorridos o pruebas indicados aquí.

Quedan pendientes la impresión física, la verificación con entidades bancarias, SMTP con proveedor real, Ubuntu Server, Docker, despliegue comercial y observabilidad de producción. Consulta la [guía de impresión](IMPRESION_TERMICA_VALIDACION.md).

La apertura de inventario debe registrar fecha, saldos y costos por sucursal mediante una conciliación inicial. La Fase 6 podrá reconocer consumo por realización de servicios y salida por entrega de productos, con referencias únicas e independientes de los abonos. [Contrato de la Fase 6](CONTRATO_TECNICO_FASE_6.md)
