# Agenda en tiempo real

`/api/v1/tenant/calendar/live` valida el origen, la cookie de acceso, la sesión y el espacio activo. Cada ciclo vuelve a validar permisos y alcance de sucursales. Los especialistas reciben señales genéricas para actualizar su agenda. Las señales incluyen tipo y secuencia, sin contenido de la cita.

~~~mermaid
sequenceDiagram
    Escritura->>SQLite: Guardar cita y señal en una transacción
    SQLite-->>Escritura: COMMIT
    Agenda->>WebSocket: Conectar con sesión y último cursor
    WebSocket->>SQLite: Leer señales del alcance
    WebSocket-->>Agenda: Secuencia y tipo
    Agenda->>API: Volver a consultar información autorizada
~~~

Cada proceso consulta señales confirmadas en SQLite. La agenda conserva el cursor durante la reconexión, vuelve a consultar al conectar y usa polling cada doce segundos si el socket falla. Un proxy debe permitir la actualización de protocolo. Cada conexión realiza lecturas periódicas, así que la carga crece con las conexiones activas.
