# Entrega de la Fase 6.1

La Fase 6.1 incorpora conteo ciego, consulta histórica de existencias y valorización, comparación autorizada de sucursales, rentabilidad con costos registrados y estados de proveedor con corte. La certificación de todas las condiciones de cierre permanece pendiente. El motor de ventas, la agenda y los registros de inventario de la Fase 6 mantienen sus referencias.

## Interfaces

| Área | Entrega |
| --- | --- |
| Inventario físico | Modal de conteo ciego, responsable, captura parcial, revisión y confirmación independiente |
| Reportes | Consulta de existencias históricas y comparativa, exportación y rentabilidad agrupada |
| Kardex | Fecha efectiva, registro, costo, lote, actor, valor y consulta de origen |
| Proveedores | Historial de compras, evidencia privada, devolución, crédito y estado a fecha de corte |
| Transferencias | Solicitud y aprobación independiente, despacho, recepción e historial |
| Finanzas | Rentabilidad con costos reales y pagos de proveedores desde caja autorizada |
| Consumos | Cantidad estimada, cantidad real, costo registrado e incidencias pendientes |

## Cambios técnicos

La revisión `0017_inventory_close` agrega un índice de consulta al Kardex. Las capturas, autorizaciones y evidencias reutilizan `inventory_documents`, `inventory_document_events`, la auditoría y el almacenamiento privado. Las políticas de tolerancia reutilizan `operational_policies`.

Los módulos principales son `backend/app/modules/inventory/historical.py`, `profitability.py` y `payable_reports.py`, junto con las rutas y flujos existentes de inventario. Las pantallas están en `frontend/src/features/inventory/` y la integración de finanzas en `frontend/src/features/pos/workspace.tsx`. El frontend pasa Prettier global. Los 26 avisos anteriores correspondían a finales de línea en Windows. `.gitattributes` conserva LF en código y pruebas. [OpenAPI](API.md)

OpenAPI registra 385 rutas y 473 operaciones en total, con 58 operaciones de inventario en 53 rutas.

## Ejecución

Desde `backend`, con el entorno virtual activo.

```powershell
python -m alembic upgrade head
python -m app.cli seed
python -m app.cli reconcile-finance
python -m app.cli reconcile-inventory
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

En terminales separadas usa `python -m app.modules.automation.worker` desde `backend` y `npm.cmd run dev` desde `frontend`. Para preparar datos ficticios ejecuta `python -m app.cli demo` en una base local. Bella Studio conserva sus aperturas y Glamour Nails permanece en Básico.

## Diagnósticos

| Base aislada | Inventario | Finanzas |
| --- | --- | --- |
| Nueva, migrada | Sin incidencias, sin movimientos | Sin incidencias, sin ventas |
| Demo de Fase 6 actualizado a 6.1 | 57 movimientos, 50 posiciones, 2 aperturas y cero incidencias | 14 ventas y cero incidencias |
| Copia histórica con devolución afectada | Hallazgo financiero preservado en `financial_issues`, sin movimientos fabricados | `refund_funds_missing`, código 1 |
| Restauración cifrada del demo | 57 movimientos con cantidades, costos y saldos idénticos al original. Dos aperturas, integridad SQLite correcta y cero errores de claves foráneas | 14 ventas y cero incidencias |

La asignación de fondos históricos requiere evidencia y revisión independiente. El diagnóstico es de solo lectura. [Reconciliación](RECONCILIACION_INVENTARIO.md)

## Resultados locales

| Verificación | Resultado |
| --- | --- |
| Pytest antes de los cambios | 141 aprobadas |
| Pytest integral final | 149 aprobadas en una sola corrida |
| Coverage.py, sentencias y ramas | 87,00 % global y 82,88 % en inventario |
| Playwright integral | 26 aprobadas |
| Prettier global del frontend | Aprobado |
| Ruff, ESLint, TypeScript y build | Aprobados |
| Alembic check | Sin operaciones pendientes |

La cobertura global supera el mínimo del 85 %. La cobertura de inventario queda por debajo de su objetivo del 85 %. [Cobertura de inventario](COBERTURA_INVENTARIO.md)

## Criterios aún abiertos

Falta completar la matriz de exports por documento y sus recorridos, las conciliaciones avanzadas de histórico y tránsito, la rentabilidad por especialista y paquete con mayor detalle operativo, más casos de concurrencia de servicios y worker y los ejemplos de demostración específicos del nuevo flujo. Las operaciones consolidadas se centran en existencias y movimientos valorizados. Pueden ampliarse con más dimensiones, controles de presentación y análisis de rotación y desperdicio. [Matriz de pruebas](MATRIZ_PRUEBAS_INVENTARIO.md)

Las verificaciones externas pendientes incluyen SMTP real, impresión térmica física, transacciones bancarias reales, Ubuntu, Docker, carga, observabilidad operativa y despliegue comercial. La evaluación para la Fase 7 sigue condicionada al cierre de los criterios críticos y a la conciliación con evidencia de las bases afectadas. [Contrato técnico de la Fase 7](CONTRATO_TECNICO_FASE_7.md)
