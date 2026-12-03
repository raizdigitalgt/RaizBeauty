# Worker comercial

Inicia el proceso desde `backend` con el Python del entorno virtual.

```powershell
..\.venv\Scripts\python.exe -m app.modules.automation.worker
..\.venv\Scripts\python.exe -m app.modules.automation.worker --once --force
```

```bash
../.venv/bin/python -m app.modules.automation.worker
../.venv/bin/python -m app.modules.automation.worker --once --force
```

Inicia el backend y el worker con la misma base de datos y la misma clave. El worker actualiza vencimientos, ejecuta decisiones programadas, genera cobros si se habilitó la renovación y registra recordatorios internos. También procesa correos pendientes y ejecuta el respaldo diario si se configura.

La base registra la programación, las claves de deduplicación y los intentos de correo. Las entregas se reclaman con una concesión temporal y reintentos con espera creciente. La cola utiliza un Message-ID estable. Si el proceso termina después de la aceptación SMTP y antes del registro local, el proveedor podría recibir el mismo mensaje otra vez.

Las fechas de expiración de invitaciones se aplican al consultar y aceptar el enlace. El estado de vencimiento se deriva de la fecha y no requiere una actualización destructiva de tokens.

`--health` devuelve código 0 cuando el último ciclo automático exitoso sigue vigente. Los fallos de una tarea revierten su transacción interna, registran un resultado sanitizado y programan una nueva ejecución. Los trabajos restantes pueden continuar. `--once --force` ejecuta una pasada manual y no sustituye a un worker continuo para la comprobación de salud.

