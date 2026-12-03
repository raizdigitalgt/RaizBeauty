# Observabilidad

`GET /api/v1/health` verifica que el proceso HTTP responde. `GET /api/v1/ready` comprueba que SQLite permite consultar la revisión aplicada. Las respuestas públicas contienen estados mínimos. La API devuelve un `X-Request-ID` generado por el servidor para correlacionar una solicitud con el evento `http_request` o `http_error`.

Los eventos estructurados salen en JSON por stdout. Incluyen fecha UTC, identificador de solicitud, método, patrón de ruta, resultado y duración. Los errores registran el tipo de excepción. Los cuerpos, los encabezados de autenticación, las credenciales, los tokens y las rutas de almacenamiento quedan fuera de esos eventos. Mantén `--no-access-log` en Uvicorn y usa la rotación de Docker, journald o un destino privado fuera del repositorio.

El Superadmin autorizado puede consultar **Estado del sistema** para ver versión, revisión Alembic, base, almacenamiento de respaldos, último respaldo, estado SMTP y actividad del worker. El panel distingue un ciclo reciente, una tarea con fallo y la falta de actividad. Una ejecución manual registra su resultado y deja el worker fuera de línea. El estado pierde vigencia tras dos minutos sin un ciclo automático. La distancia temporal es deliberada porque el proceso corre sin un registro de apagado garantizado.

Los contadores agrupan las ejecuciones programadas y el estado de la cola. El estado SMTP indica si el transporte está habilitado y el resultado de la última prueba. La aceptación por el servidor SMTP carece de confirmación del buzón de destino.
