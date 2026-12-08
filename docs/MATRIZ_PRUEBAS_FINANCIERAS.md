# Matriz de pruebas financieras

## Criterios de cierre con revisión 0015

| Criterio | Implementación | Prueba ejecutada | Resultado y límite |
| --- | --- | --- | --- |
| Editar cuenta abierta y con abonos | `pos/service.py`, editor POS | `test_edit_open_and_partial_with_competing_version`, `phase-pos-closure.spec.ts` | Cambios versionados, precio de servidor y rechazo de editar una venta liquidada. |
| Conservar línea histórica | `pos/service.py` | `test_split_deposit_refund_and_restore` | Paso de cita con mismo identificador e importe. |
| Fraccionar y liberar un anticipo | `checkout.py`, `funds.py`, Alembic 0015 | `test_split_deposit_refund_and_restore`, `phase-pos-closure.spec.ts` | Saldo y referencias comprobados. El navegador ejercitó aplicación y saldo restante. |
| Desglosar devoluciones sucesivas | `checkout.py` | `test_split_deposit_refund_and_restore`, `phase-pos-closure.spec.ts` | Orígenes y acumulación comprobados en backend, y primera devolución parcial en navegador. |
| Corregir referencia y asignación | `funds.py`, `approvals.py` | `test_payment_document_and_reassignment_preserve_sources`, `test_reassignment_competes_with_abono_and_preserves_both_accounts`, `phase-pos-closure.spec.ts` | Pago original intacto, saldos conciliados y un ganador en escrituras concurrentes. El navegador comprobó corrección documental y revisión en otra sesión. |
| Concurrencia de anticipo y conciliación | `checkout.py`, `funds.py` | `test_reconciliation_competes_with_application_without_overspending` | Un solo ganador con saldo y estado de aprobación comprobados. |
| Restaurar con nuevos registros | `backups/service.py`, `pos/reconciliation.py` | `test_split_deposit_refund_and_restore` | Comprueba tramos, devoluciones, correcciones y autorizaciones. El reintento en la copia devolvió el resultado persistido. |
| Demostraciones | `pos/demo.py` | `test_demo_editable_and_partial_examples_are_idempotent` | Cuentas y correcciones conservaron sus identificadores en dos ejecuciones. |
| Inventario | `docs/CONTRATO_TECNICO_FASE_6.md` | Revisión del contrato | Identifica los eventos físicos y las referencias financieras. |

| Escenario | Prueba dedicada o previa | Alcance |
| --- | --- | --- |
| Variante, complemento, paquete | `test_variant_addon_package_and_snapshot`, Playwright de integridad financiera | Cotización, selección, cantidades, persistencia y distribución. |
| Venta desde cita histórica y aplicación de anticipo | `test_completed_appointment_and_deposit_applied_once` | Backend, cobro y conflicto de aplicación doble. |
| Precio autorizado y precio alterado | `test_price_request_and_checkout_race`, Playwright de integridad financiera | Independencia, importe exacto y carrera contra cobro. |
| Arqueo con diferencia y cierre independiente | `test_cash_review_freezes_corrects_and_closes`, Playwright de integridad financiera | Backend y navegador, bloqueo de cobros en efectivo y transferencias, corrección y cierre idempotente. |
| Compensación autorizada | `test_compensation_race_minor_and_restoration` | Backend, solicitudes concurrentes, reversión parcial y restauración. |
| Devolución parcial | `test_mixed_checkout_idempotency_receipt_refund_and_cash` | Backend, línea y caja. |
| Comisión y propina | `test_specialist_statement_settlements_and_thermal_receipt` | Backend, liquidaciones y estados. |
| Aislamiento multitenant | `test_variant_addon_package_and_snapshot` | Backend, catálogo de otro negocio. |
| Restricción por sucursal | Pruebas previas de alcance | Falta un recorrido propio de aprobación desde sucursal ajena. |
| Tablet | `phase-financial-stabilization.spec.ts` | POS a 820 px. |

Las pruebas concurrentes de backend también comprobaron importes y registros para transferencia frente a cierre, liquidación de una misma propina, abonos sobre el mismo saldo y emisión simultánea de comprobantes. Los casos existentes conservan cobro frente a cierre, aplicación duplicada de anticipo y devoluciones competidoras.

Quedan por ampliar los recorridos de navegador para reasignación monetaria, restricción por sucursal, compensación del libro y liquidaciones. El reintento con clave repetida se verifica mediante conexiones independientes. También se ejecutaron carreras de devolución frente a liquidación y de aprobación frente a corrección del arqueo. Queda pendiente una desconexión de transporte real.
