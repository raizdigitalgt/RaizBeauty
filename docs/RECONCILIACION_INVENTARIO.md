# Reconciliación de inventario

Ejecuta `python -m app.cli reconcile-inventory` desde `backend`. Agrega `--id UUID` para limitar el informe a un negocio. La salida JSON detalla el número de posiciones, aperturas y movimientos. Se reconstruyen saldos y se verifican alcances, lotes, orígenes, pagos, devoluciones y reservas. Traslados y consumos abiertos aparecen entre los pendientes. Las incidencias financieras aparecen en `financial_issues`.

El comando opera en modo de lectura y usa código 1 para las inconsistencias de inventario. Consulta también `python -m app.cli reconcile-finance` para obtener el estado y el código de salida del diagnóstico financiero.
