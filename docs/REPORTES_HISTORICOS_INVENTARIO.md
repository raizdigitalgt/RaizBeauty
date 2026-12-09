# Reportes históricos de inventario

En **Inventario → Reportes**, elige el período o la fecha de corte. La pantalla interpreta las fechas en la zona horaria del dispositivo y transmite un instante ISO con zona. El API admite además el límite de registro `recorded_through`, categoría y lote.

La reconstrucción incluye movimientos cuya fecha efectiva y registro se encuentran dentro del corte correspondiente. La apertura se hace efectiva al confirmarse. Las demás operaciones vigentes se hacen efectivas al registrarse. Un movimiento después del corte no cambia el resultado anterior. Los documentos de Fase 6 conservan sus instantes originales.

Por almacén y artículo, la suma en milésimas de las entradas y salidas da el saldo. Para un período se muestran saldo inicial, entradas, salidas, saldo final y desglose por tipo. El valor histórico suma los valores firmados en unidades menores. El promedio unitario usa cantidad y valor del almacén en ese mismo corte. La asignación de valor de la posición entre los lotes usa la proporción de cantidades y distribuye exactamente los centavos remanentes. Los datos de los movimientos por lote conservan su valor original.

Los filtros de catálogo se resuelven con la clasificación y las etiquetas vigentes. Las cantidades y los costos provienen del Kardex histórico.
