# Productos y unidades

Inventario amplía `products` con unidad base, categoría, marca, mínimo, lotes y una referencia opcional a `material_catalog`. El POS y los consumos comparten la misma identidad física. El catálogo conserva la configuración comercial de productos y las recetas operativas de servicios.

La cantidad se guarda en milésimas. Una conversión multiplica por un numerador y divide por un denominador. Para una caja de 12, 1 000 milésimas de caja equivalen a 12 000 milésimas de la unidad base. La operación rechaza cantidades no representables. El historial de movimientos fija el vínculo operativo, la unidad base y las conversiones configuradas.
