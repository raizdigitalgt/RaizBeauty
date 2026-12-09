# Inventarios físicos

Se registra un borrador por almacén con producto, lote, cantidad contada y costo de eventuales sobrantes. Al guardar se captura la cantidad esperada. El creador envía el conteo a revisión y otro usuario confirma.

La confirmación compara nuevamente la existencia con la cantidad esperada para evitar aplicar un conteo desactualizado. Si cambió, documenta un nuevo conteo. El registro de revisión conserva la versión y el motivo.

La modalidad ciega, la captura y la revisión versionada están descritas en [Conteo ciego](CONTEO_CIEGO.md).
