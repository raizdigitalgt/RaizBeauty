# Concurrencia de citas

La Fase 4.1 añade las ocupaciones provisionales de los pasos anteriores al resolver un solapamiento. La ampliación de un paso y el desplazamiento de una serie revalidan en la misma transacción que reemplaza sus ocupaciones. Las señales WebSocket se guardan en esa transacción y se consultan tras confirmar.

SQLite usa WAL, claves foráneas, cinco segundos de espera y `BEGIN IMMEDIATE` para las escrituras. El servidor vuelve a consultar después de tomar el bloqueo. Las ocupaciones de un especialista se verifican en todo el tenant. Los recursos se verifican dentro de la sucursal.

~~~mermaid
sequenceDiagram
    participant Panel
    participant API
    participant SQLite
    Panel->>API: Enviar selección y clave idempotente
    API->>SQLite: BEGIN IMMEDIATE
    API->>SQLite: Consultar permisos, horarios y ocupaciones
    alt Conjunto compatible
        API->>SQLite: Guardar cita, pasos, ocupaciones, eventos y resultado
        API->>SQLite: COMMIT
        API-->>Panel: Cita registrada
    else Posición ocupada o versión antigua
        API-->>Panel: HTTP 409
    end
~~~

La clave repetida con el mismo contenido recupera el resultado. Cambiar el contenido con la misma clave devuelve 409. Una base ocupada devuelve 503. La reprogramación comprueba la versión y excluye temporalmente sus propias ocupaciones de la consulta. Cancela o reemplaza las ocupaciones dentro de la misma transacción. El worker usa el mismo límite de escritura. Los cambios de jornada, bloqueos y horas de sucursal comprueban las ocupaciones futuras antes de guardar.
