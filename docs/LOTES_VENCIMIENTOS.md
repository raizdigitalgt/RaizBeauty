# Lotes y vencimientos

Los lotes se identifican por producto y código dentro del tenant. El vencimiento se conserva desde el primer registro. Las salidas normales eligen primero el lote de vencimiento más cercano. Un lote se considera vencido a partir del día siguiente al vencimiento informado, según la zona horaria de la sucursal.

Cuarentena, bloqueos manuales y lotes vencidos quedan fuera de entrega y consumo. El worker avisa una vez por lote y estado al acercarse el vencimiento o al vencerlo. Los permisos de ajuste autorizan el bloqueo global del lote y registran el motivo.
