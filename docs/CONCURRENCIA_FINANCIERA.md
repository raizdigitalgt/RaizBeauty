# Concurrencia financiera

SQLite serializa operaciones mediante BEGIN IMMEDIATE. La clave idempotente vincula tenant, actor y contenido. Una repetición devuelve el resultado y un cambio de contenido devuelve conflicto. El número de versión protege los cambios sobre una cuenta. Los correlativos son atómicos y únicos por tenant, sucursal y serie.

```mermaid
sequenceDiagram
    POS->>API: Enviar versión, importes y clave
    API->>SQLite: BEGIN IMMEDIATE
    API->>SQLite: Validar saldo, caja, medios y anticipos
    API->>SQLite: Guardar pagos, caja, comisiones y comprobante
    SQLite-->>API: COMMIT
    API-->>POS: Resultado idempotente
```
