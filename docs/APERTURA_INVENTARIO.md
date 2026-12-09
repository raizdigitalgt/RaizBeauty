# Apertura de inventario

1. Ejecuta `python -m app.cli reconcile-finance` y conserva la evidencia de las incidencias de la sucursal.
2. En **Inventario → Catálogo y almacenes**, crea los almacenes y vincula los productos del POS a una unidad base.
3. Selecciona la sucursal. En **Registrar apertura**, indica su fecha operativa actual y documenta el conteo, las cantidades, los lotes y el costo total de cada línea.
4. Revisa el borrador. Confirma con la versión actual y un motivo. El asiento y la confirmación se guardan en la misma transacción.
5. Comprueba existencias y movimientos `OPENING`. Repite por cada sucursal.

Las ventas creadas antes de la confirmación están fuera del control físico. La migración crea el esquema vacío. Una sucursal con incidencias financieras de ventas detectadas por el diagnóstico queda pendiente de resolverlas.
