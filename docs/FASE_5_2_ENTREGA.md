# Fase 5.2 · Integridad financiera del POS

La revisión 0014 amplía las autorizaciones existentes para abarcar ventas, sesiones de caja y movimientos del libro. Una solicitud tiene un solo destino. La migración conserva los ajustes asociados a autorizaciones de ventas y añade un snapshot del arqueo en revisión.

- Backend en `backend/app/modules/pos`, modelo, migración, permisos y catálogo de operaciones.
- Frontend en `frontend/src/features/pos`, configurador, carrito, autorizaciones, caja y compensaciones.
- Pruebas en `backend/tests/test_financial_integrity.py` y `frontend/tests/phase-financial-integrity.spec.ts`.

Desde `backend`, con el entorno virtual activo.

```powershell
python -m alembic upgrade head
python -m alembic check
python -m app.cli seed
python -m app.cli demo
python -m app.cli reconcile-finance
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Desde `frontend`, ejecuta `npm.cmd run dev`. Las cuentas ficticias ingresan por `/acceso`. Para revisar una solicitud de Bella Studio desde una segunda sesión usa `admin.bella-studio@example.com`.

[Matriz de pruebas](MATRIZ_PRUEBAS_FINANCIERAS.md) · [Contrato de inventario](CONTRATO_TECNICO_FASE_6.md)

## Resultados

- 117 pruebas pasaron en la corrida integral. Las carreras de aprobación frente a corrección de arqueo y devolución frente a liquidación pasaron también en ejecuciones dirigidas posteriores.
- La cobertura global fue 87,87 % de líneas y ramas, sobre el mínimo de 85 %. Playwright pasó los 21 recorridos. Ruff, ESLint, TypeScript, Prettier en los archivos modificados, Alembic check y build de producción pasaron.
- OpenAPI generó 330 rutas y 412 operaciones. La copia de 0013 conservó la venta de 12.950 centavos y el ajuste de −450 centavos. La comprobación de claves foráneas y el diagnóstico de la copia terminaron sin incidencias.
- El respaldo de prueba conservó una compensación parcial y su autorización consumida. El diagnóstico de la base restaurada terminó sin incidencias.

| Módulo financiero | Cobertura de líneas y ramas |
| --- | ---: |
| Autorizaciones | 86,08 % |
| Caja | 89,09 % |
| Cobro | 82,14 % |
| Demostración | 91,00 % |
| Libro financiero | 87,53 % |
| Dashboard | 90,35 % |
| Modelos | 100 % |
| Precios | 89,29 % |
| Cuentas por cobrar | 86,96 % |
| Diagnóstico | 72,03 % |
| API POS | 86,23 % |
| Esquemas | 95,97 % |
| Servicio POS | 81,58 % |

Los riesgos de cobertura se concentran en el diagnóstico de datos alterados, las variantes de errores y reintentos de cobro y las transiciones de carritos con precios autorizados.

## Cierre local mediante revisión 0015

La revisión 0015 preserva las aplicaciones existentes, permite registrar varios tramos por anticipo e incorpora `sale_fund_corrections`. Los tramos de devoluciones nuevas se guardan en el snapshot del documento. Las correcciones reutilizan la aprobación independiente y conservan la asignación y el comprobante originales. La migración de prueba conservó la venta de 12.950 centavos y el ajuste de −450 centavos. Alembic check, claves foráneas y el diagnóstico de esa copia se completaron sin incidencias.

El editor posterior a la creación permite modificar variantes, complementos y cantidades, y conserva los pasos históricos de las citas. Una venta con abonos admite cambios mientras exista saldo suficiente para los pagos confirmados, anticipos y pagos pendientes. Los cambios extraordinarios aplicados y las ventas pagadas mantienen bloqueada la edición ordinaria.

El conjunto de demostración agrega cuentas editables y parcialmente pagadas en ambos salones. Bella Studio, con finanzas avanzadas, incluye un anticipo fraccionado, saldo disponible, corrección de aplicación, corrección documental, autorizaciones consumidas y devolución parcial. La segunda ejecución conservó los mismos identificadores e importes.

Las devoluciones antiguas sin fuentes suficientes se identifican para conciliación autorizada. En una copia migrada con una de esas devoluciones el diagnóstico devolvió `refund_funds_missing` y código 1. Se requiere evidencia del origen antes de atribuir esos fondos. El [contrato de inventario](CONTRATO_TECNICO_FASE_6.md) distingue referencias financieras y eventos físicos.

La API de revisión 0015 genera 332 rutas y 415 operaciones. Abre la venta para solicitar y aplicar correcciones. Las rutas `GET/POST /tenant/sales/{identifier}/fund-corrections` registran y consultan correcciones. La descarga usa el identificador de la corrección y el archivo queda restringido al alcance de la cuenta.

Playwright aprobó 24 recorridos en la corrida integral. Los tres recorridos nuevos comprobaron edición de conceptos, corrección documental con revisión independiente y fraccionamiento de anticipo con devolución. En la copia restaurada se repitió una solicitud con la clave original y se obtuvo la respuesta almacenada. El diagnóstico de esa copia emitió cero incidencias.

La corrida integral de Pytest sobre el estado final aprobó **126 pruebas** y midió **87,72 %** de cobertura combinada de líneas y ramas. Pasaron Ruff, ESLint, TypeScript, Prettier sobre el código de POS y el recorrido nuevo, y el build de producción. Los focos de cobertura financiera por debajo de 90 % incluyen correcciones de fondos (72,37 %), diagnóstico (79,86 %), cuentas por cobrar (82,00 %), servicio POS (83,07 %), cobro (84,39 %), dashboard (84,60 %) y autorizaciones (86,21 %).

El cierre local queda verificado para el flujo nuevo. Una base con devoluciones antiguas sin origen permanece pendiente de conciliación documental antes de considerar cerrado su historial. El alcance directo de reasignación electrónica exige el mismo cliente y sucursal. El anticipo sigue vinculado a la cuenta de su cita.

Continúan pendientes las verificaciones en impresora térmica física, SMTP real, bancos, Ubuntu, Docker y producción.
