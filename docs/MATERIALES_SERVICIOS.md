# Materiales por servicio

Con el entitlement de insumos, crea materiales con unidad configurable y costo menor unitario. En la ficha del servicio identifica el material, la variante opcional, la cantidad en milésimas y el desperdicio en puntos básicos. Si una variante define el mismo material, su cantidad sustituye a la base.

La estimación multiplica costo × cantidad × (1 + desperdicio) y redondea cada línea a la unidad monetaria menor con `ROUND_HALF_UP`. El catálogo solo registra costos estimados.
