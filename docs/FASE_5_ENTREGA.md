# Fase 5 · Punto de venta y caja

El módulo registra cobros operativos del salón en SQLite, con un libro separado de la facturación de suscripciones. Incluye cuentas de citas completadas, catálogo comercial, caja, medios de pago, crédito, anticipos, propinas, comisiones, liquidaciones, devoluciones y comprobantes.

| Área | Código principal |
| --- | --- |
| Modelo y migración | `backend/app/modules/pos/models.py`, `backend/alembic/versions/0012_salon_financial_operations.py` |
| Carrito, cobro y recuperación | `backend/app/modules/pos/{router,service,checkout}.py` |
| Caja, finanzas y reportes | `backend/app/modules/pos/{cash,finance}.py` |
| Interfaz y pruebas | `frontend/src/features/pos/workspace.tsx`, `backend/tests/test_pos.py`, `frontend/tests/phase-five.spec.ts` |

Con el entorno virtual activo, desde `backend`:

```powershell
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m app.cli seed
python -m app.cli demo
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Ejecuta `python -m app.modules.automation.worker` desde otra terminal del backend y `npm.cmd run dev` desde el frontend. El demo está limitado a desarrollo y pruebas.

Para probar una atención, registra la llegada, inicia y completa los servicios ejecutados y completa la cita. Abre su cuenta en la agenda o en Cuentas pendientes. Si cobrarás en efectivo, abre primero una caja en la sucursal. Selecciona los medios de pago, confirma el importe, abre el comprobante de 80 mm y registra el arqueo o cierre.

## Resultados locales

| Verificación | Resultado |
| --- | --- |
| Pytest y Coverage.py | 101 pruebas aprobadas. Cobertura de 86,63 % de líneas y ramas, sobre el mínimo de 85 % y por debajo del objetivo de 90 %. |
| Playwright | 18 recorridos aprobados. El nuevo flujo cubre apertura, venta mixta, vuelto, comprobante y cierre con diferencia. |
| Calidad | Ruff, ESLint, TypeScript, Prettier y build de producción aprobados. |
| Migración | 0012 creó 17 tablas y conservó el contenido de las 74 existentes en la copia verificada. Alembic check e integridad referencial aprobados. |
| API | 389 operaciones OpenAPI en total. |
| Concurrencia | Se comprobaron aplicaciones duplicadas de anticipo, aperturas, reembolsos, confirmaciones de pago, liquidaciones y cobro frente a cierre. |
| Respaldos | La restauración financiera de 1.916.928 bytes conservó una venta, dos medios de pago y el comprobante. La suite también restauró una base sintética de 144.592.896 bytes. |
| Demo | Dos pasadas conservaron dos ventas de muestra, una por negocio. |

## Pendientes

La matriz completa de recorridos Playwright sigue pendiente. La API tiene operaciones de carrito, descuentos y adjuntos que todavía no están expuestas en todos los formularios. Faltan el tablero financiero completo, el estado de cuenta y la antigüedad de deuda, y mayor desglose de reportes. La conciliación de anticipos históricos se registra explícitamente y no genera caja retroactiva. La impresión se validó mediante vista previa y PDF, con hardware térmico pendiente. También quedan pendientes transacciones bancarias, SMTP real y despliegues externos.

- [Punto de venta](PUNTO_DE_VENTA.md)
- [Ventas y pagos](VENTAS_Y_PAGOS.md)
- [Integración de citas](INTEGRACION_CITAS_POS.md)
- [Control de caja](CONTROL_CAJA.md)
- [Arqueos y cierres](ARQUEOS_Y_CIERRES.md)
- [Cuentas por cobrar](CUENTAS_POR_COBRAR.md)
- [Finanzas operativas](FINANZAS_OPERATIVAS.md)
- [Comisiones y liquidaciones](COMISIONES_Y_LIQUIDACIONES.md)
- [Propinas](PROPINAS.md)
- [Comprobantes](COMPROBANTES_TERMICOS.md)
- [Devoluciones y anulaciones](DEVOLUCIONES_Y_ANULACIONES.md)
- [Concurrencia financiera](CONCURRENCIA_FINANCIERA.md)
- [Contrato de la Fase 6](CONTRATO_TECNICO_FASE_6.md)
