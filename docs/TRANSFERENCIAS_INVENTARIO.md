# Transferencias de inventario

Ambos almacenes deben pertenecer al mismo tenant y a sucursales con apertura confirmada. El actor debe tener acceso a las dos sucursales. El despacho retira cantidades y conserva su valor en el documento de tránsito. Cada recepción toma solamente las cantidades y lotes pendientes. El saldo en tránsito mantiene la diferencia hasta que pueda recibirse o se investigue.

```mermaid
stateDiagram-v2
    [*] --> DRAFT
    DRAFT --> IN_TRANSIT
    IN_TRANSIT --> PARTIAL
    IN_TRANSIT --> RECEIVED
    PARTIAL --> RECEIVED
```

Un revisor distinto del creador puede resolver el saldo pendiente como un faltante documentado, o ingresar el saldo a cuarentena en el destino. La cuarentena conserva el valor de origen y excluye las unidades de la disponibilidad. El diagnóstico verifica la conservación de cantidades y costo de los traslados.
