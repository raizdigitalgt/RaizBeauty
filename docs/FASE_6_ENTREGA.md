# Entrega local de la Fase 6

La implementación cubre el núcleo operativo de inventario. La matriz indica las verificaciones y los apartados pendientes de cierre. [Matriz de pruebas](MATRIZ_PRUEBAS_INVENTARIO.md)

## Alcance

- Apertura explícita por sucursal, catálogo vinculado al POS y a materiales de servicio, unidades, almacenes, lotes, cuarentena, stock reservado y Kardex.
- Compras aprobadas por otro usuario, recepciones parciales, prorrateo de costos, obligaciones, pagos y devoluciones al proveedor con crédito separado.
- Transferencias con cantidades y valores en tránsito. Conteos confirmados bajo revisión independiente, corrección por diferencia y diagnóstico de saldos.
- Consumo registrado al realizar un servicio de agenda o POS. Las ventas admiten reservas, entregas únicas y devoluciones físicas independientes del reembolso.
- Pantallas Dark Beauty, historial, resumen de inventario, reposición con borrador, CSV auditado, avisos configurables del worker y diagnóstico CLI.
- Comprobantes privados de recepción, pago y conteo. Su descarga aplica permisos y el alcance de sucursal.
- La migración agrega 13 tablas. OpenAPI registra 372 rutas y 459 operaciones en total, con 44 operaciones de inventario en 40 rutas. [Modelo](BASE_DE_DATOS.md) · [Operaciones](API.md)

## Archivos principales

| Área | Archivos |
| --- | --- |
| Migración y registro | `backend/alembic/versions/0016_inventory.py`, `backend/app/database/models.py`, `backend/app/main.py` |
| Inventario | `backend/app/modules/inventory/` |
| Integraciones | `backend/app/cli.py`, módulos de agenda, worker, catálogo comercial, operaciones, POS y roles |
| Pantallas | `frontend/src/features/inventory/`, espacio de POS y navegación del salón |
| Pruebas | `backend/tests/test_inventory.py`, `frontend/tests/phase-six.spec.ts` y aserciones de la revisión en pruebas existentes |

## Ejecución local

Desde `backend`, con el entorno virtual activado.

```powershell
python -m alembic upgrade head
python -m app.cli seed
python -m app.cli demo
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

En otra terminal, ejecuta `python -m app.modules.automation.worker` desde `backend`. Desde `frontend`, ejecuta `npm.cmd run dev`. Las entradas del demo se limitan a los negocios ficticios. El flujo de apertura real se realiza por separado. [Apertura de inventario](APERTURA_INVENTARIO.md)

Para verificar el backend localmente, ejecuta `python -m pytest --cov=app`, `ruff check app tests` y `python -m alembic check` desde `backend`. Desde `frontend`, usa `npm.cmd run lint`, `npm.cmd run typecheck`, `npm.cmd run build` y `npm.cmd run test:e2e`. Playwright prepara su propia base de pruebas.

## Flujo para comprobar

1. Accede con `propietario.bella-studio@example.com`. En un entorno de prueba nuevo, vincula un producto y un material a una unidad base y configura almacenes de venta y servicios. Registra y confirma la apertura en cada sucursal que quieras utilizar.
2. En **Compras**, crea un proveedor y una orden. Envíala a revisión. Ve a la misma orden con `admin.bella-studio@example.com` y apruébala. Recibe una parte, registra el flete y confirma la segunda recepción con otra factura.
3. Consulta el costo y las entradas en el Kardex. Abre **Cuentas por pagar** y registra un pago de prueba. Comprueba que el saldo se actualiza y revisa el vínculo de caja si el método usa efectivo de una sesión.
4. Despacha una transferencia y recibe parte. Comprueba unidades y costo que siguen en tránsito. Completa la recepción y revisa el valor del destino.
5. Crea una venta nueva. Reserva un producto y confirma la entrega desde el almacén. Abona o paga la cuenta y revisa el Kardex. Registra un reembolso y luego una devolución física.
6. Realiza un servicio con materiales. Consulta el costo real o el consumo pendiente cuando falten existencias. Ejecuta `python -m app.cli reconcile-finance` y `python -m app.cli reconcile-inventory`.

## Verificación local

- Migración desde la revisión 0015 en una copia local y `alembic check` sin operaciones pendientes.
- Demo ejecutado dos veces. Bella Studio conserva 25 artículos vinculados y dos aperturas. Glamour Nails conserva la cobertura del contrato Básico.
- `reconcile-inventory` en la base demo comprobó 57 movimientos, 50 posiciones y dos aperturas con cero incidencias. `reconcile-finance` comprobó 14 ventas con cero incidencias.
- En la copia histórica de una devolución sin origen documentado, `reconcile-finance` informó `refund_funds_missing` con código 1. Inventario conservó el hallazgo en `financial_issues`, con cero movimientos generados por la migración.
- La restauración aislada recuperó 57 movimientos y dos aperturas en `0016_inventory`. SQLite devolvió `ok` en integridad y cero incidencias de claves foráneas.
- Pytest registró 138 pruebas aprobadas en la corrida integral y tres pruebas nuevas aprobadas en corridas dirigidas. Las 141 pruebas cubren las 126 preexistentes y 15 de inventario. Coverage.py combinó líneas y ramas de las corridas con el mismo código de aplicación. El resultado global fue 87,15 % y el módulo de inventario alcanzó 83,19 %.
- Playwright ejecutó las 26 pruebas de la suite. Las pruebas de concurrencia verificaron la última unidad, la recepción única de compras, pagos de proveedor, reserva contra despacho y devolución física, mediante clientes con conexiones independientes. [Matriz de pruebas](MATRIZ_PRUEBAS_INVENTARIO.md)
- Ruff, ESLint, TypeScript y build de producción pasaron. Prettier pasó para los archivos del frontend modificados. La revisión global señaló 26 archivos preexistentes fuera del cambio.

### Cobertura por módulo de aplicación

| Módulo | Cobertura | Módulo | Cobertura |
| --- | ---: | --- | ---: |
| Citas | 81,51 % | Auditoría | 100 % |
| Autenticación | 93,69 % | Automatización | 90,03 % |
| Respaldos | 88,34 % | Facturación SaaS | 92,34 % |
| Comercial | 92,15 % | Comunicaciones | 92,61 % |
| Inventario | 83,19 % | Notificaciones | 81,54 % |
| Operaciones | 88,07 % | POS | 86,00 % |
| Reportes | 93,01 % | Roles | 97,81 % |
| Sesiones | 100 % | Configuración | 94,80 % |
| Soporte | 92,37 % | Negocios | 92,33 % |
| Usuarios | 88,98 % | Utilidades compartidas | 96,89 % |

## Pendientes de cierre

Quedan pendientes el conteo ciego, la identificación de herramientas reutilizables, los reportes a fecha de corte y multisucursal, las exportaciones Excel y PDF, los gráficos operativos y el cálculo integral de rentabilidad con comisiones y devoluciones. La configuración de alertas, la descarga de comprobantes, el crédito de proveedor y el pago desde caja quedan disponibles mediante la API y requieren pantallas específicas. Los ajustes se aplican por conteo confirmado. El demo cubre apertura, compras, cuentas por pagar, transferencias y conteos. Los escenarios de consumo y devolución física se generan en pruebas. La cobertura de inventario aún tiene casos de concurrencia y recorridos de navegador por ampliar.

La certificación se realizó en Windows, con SQLite y Chrome local. Para la siguiente fase, usar los identificadores históricos del POS, conservar la independencia entre autorización monetaria, documento fiscal y movimiento físico y completar primero los criterios de inventario pendientes. [Contrato técnico para la Fase 7](CONTRATO_TECNICO_FASE_7.md)

El avance de conteo ciego, reportes, rentabilidad y pruebas se documenta en [Entrega de la Fase 6.1](FASE_6_1_ENTREGA.md).
