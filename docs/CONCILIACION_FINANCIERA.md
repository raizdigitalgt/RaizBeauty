# Conciliación financiera

El CLI devuelve código 1 si detecta incidencias. Comprueba las referencias a aprobaciones consumidas, precios, arqueos y compensaciones. [Compensaciones financieras](COMPENSACIONES_FINANCIERAS.md)

La vista de Finanzas permite confirmar o rechazar pagos electrónicos manualmente. La confirmación opera sobre la versión actual de la venta. Al rechazar se exige un motivo y se libera el importe pendiente para intentar otro pago. Los anticipos pueden aplicarse en varios tramos dentro del saldo reconocido.

Desde la venta se solicita una corrección documental de pago, una reversión electrónica, una reasignación para el mismo cliente y sucursal o una corrección de anticipo. El revisor independiente autoriza una versión y un importe concretos. Los pagos originales se conservan y los cambios se registran como asientos separados.

Diagnóstico local desde `backend` con el entorno virtual activo.

```powershell
python -m app.cli reconcile-finance
python -m app.cli reconcile-finance --id <uuid-negocio>
```

El comando abre una sesión de lectura e informa diferencias entre líneas, pagos, anticipos, devoluciones, propinas, liquidaciones, movimientos y correlativos. También indica citas completadas cuyo POS aún no se generó. Una incidencia requiere revisar la fuente y ejecutar la operación compensatoria autorizada.

Para comprobar un respaldo, restaura en un directorio separado y ejecuta el diagnóstico con `DATABASE_URL` apuntando al SQLite restaurado. Ejecuta `PRAGMA foreign_key_check` antes de usarlo para análisis.
