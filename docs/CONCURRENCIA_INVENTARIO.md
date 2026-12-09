# Concurrencia de inventario

Las escrituras HTTP usan las sesiones existentes con `BEGIN IMMEDIATE` en SQLite. El lector opera en WAL. Las operaciones de inventario reutilizan `Idempotency-Key` y un hash de los datos. La misma clave y contenido recuperan el resultado. Los documentos autorizables verifican su versión. El Kardex aplica unicidad por tenant y origen físico.

```mermaid
sequenceDiagram
    participant A as Solicitud A
    participant B as Solicitud B
    participant DB as SQLite
    A->>DB: BEGIN IMMEDIATE
    B->>DB: Espera turno de escritura
    A->>DB: Verifica saldo, guarda movimiento y confirma
    DB-->>B: Adquiere turno
    B->>DB: Verifica el saldo actualizado
```

La prueba de última unidad usa dos clientes y conexiones independientes. Espera un 200, un 409 y una sola salida.

El conteo ciego captura la cantidad teórica en la misma transacción que la lectura física. La aplicación independiente revisa la versión y conserva movimientos posteriores. [Conteo ciego](CONTEO_CIEGO.md).
