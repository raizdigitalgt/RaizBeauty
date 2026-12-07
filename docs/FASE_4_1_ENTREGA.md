# Fase 4.1 · Estabilización de agenda

La agenda reutiliza SQLite, los permisos existentes y el motor de cotización. La relación explícita entre servicios habilita solapamientos por sucursal. Las series permiten previsualizar, excluir fechas, mover ocurrencias futuras y cancelar fechas futuras. El detalle distingue el estado de la cita, los anticipos y el procesamiento de los correos.

| Área | Archivos principales |
| --- | --- |
| Motor, citas y series | `backend/app/modules/appointments/{engine,service,router,extended}.py` |
| Sincronización y mensajes | `backend/app/modules/appointments/{realtime,messages,automation}.py` |
| Reportes | `backend/app/modules/appointments/consolidated.py` |
| Interfaz | `frontend/src/features/appointments/` y `frontend/src/features/operations/module.tsx` |
| Migraciones | `0010_agenda_signals.py`, `0011_booking_messages.py` |
| Pruebas nuevas | `backend/tests/test_appointment_stabilization.py`, `frontend/tests/phase-four-stabilization.spec.ts` |

Desde `backend`, con el entorno virtual activo:

~~~powershell
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m app.cli seed
python -m app.cli demo
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
~~~

En terminales separadas, ejecuta `python -m app.modules.automation.worker` desde `backend` y `npm.cmd run dev` desde `frontend`. El seed actualiza permisos y entitlements. El comando demo es interactivo y está restringido a desarrollo y pruebas.

- [Servicios simultáneos](SERVICIOS_SIMULTANEOS.md)
- [Agenda en tiempo real](AGENDA_TIEMPO_REAL.md)
- [Citas recurrentes](CITAS_RECURRENTES.md)
- [Comunicaciones](COMUNICACIONES_CLIENTES.md)
- [Reportes multisucursal](REPORTES_MULTISUCURSAL.md)

Las verificaciones externas pendientes incluyen un proveedor SMTP real, Ubuntu, Docker, el despliegue y la observabilidad de producción.

## Verificación local

| Verificación | Resultado |
| --- | --- |
| Pytest y Coverage.py | 94 pruebas aprobadas. Cobertura de líneas y ramas de 88,41 %. El mínimo es 85 % y el objetivo es 90 %. |
| Playwright | 17 recorridos aprobados. El nuevo recorrido agrupó sincronización entre sesiones, redimensionamiento, reconexión y creación visual de la serie. |
| Calidad y compilación | Ruff, ESLint, TypeScript, Prettier y build de producción aprobados. |
| Migración | Una copia de 0009 migró a 0011. Se comparó el contenido de las 72 tablas existentes. Alembic check e integridad referencial aprobados. |
| Concurrencia | Dos solicitudes paralelas compitieron por las mismas ocupaciones. La capacidad insuficiente rechazó ambas, y la capacidad suficiente dejó una sola cita. Una ampliación y una reserva concurrentes conservaron un único resultado compatible. |
| WebSocket | Se verificó una escritura desde otra sesión, la recuperación por cursor, el origen autorizado y la revocación. |
| Series y reportes | Se verificaron fechas personalizadas, desplazamiento futuro, ocupación ponderada con dos sucursales, exportaciones y aislamiento. |
| SMTP y recordatorios | La prueba simuló un fallo de transmisión y un reintento correcto. Se comprobó el consentimiento, la invalidación al reprogramar y el límite de reenvío. |
| Respaldos | La restauración de 1.601.536 bytes conservó citas, señales y correo cifrado. La prueba heredada restauró 144.273.408 bytes sintéticos. |
| Demo | Dos ejecuciones conservaron 21 citas, seis de ellas en series. La cola de correo a clientes demo quedó vacía. |

OpenAPI registró 328 operaciones REST. El WebSocket se documenta de forma independiente en la guía de sincronización.

## Alcance pendiente

- La compatibilidad de servicios se define por pares y sucursal. La versión actual no modela habitaciones del cliente ni un grafo de dependencias adicional al orden y los inicios relativos. Los paquetes se ejecutan en secuencia.
- El ajuste visual usa un deslizador accesible. El detalle conserva el formulario y la API admite una vista previa transaccional. Los reportes consolidados ofrecen más filtros por API que en el panel.
- Las plantillas por negocio se editan en las políticas del salón y producen texto plano. Quedan pendientes el logotipo y el color en el correo, y el envío de enlaces de gestión en mensajes.
- La recuperación de eventos utiliza SQLite. Las señales se conservan sin purga automática y cada cliente conectado efectúa lecturas periódicas. La conciliación de entregas externas tras restaurar un respaldo sigue siendo operativa.
- Falta completar todos los recorridos Playwright enumerados en la especificación y algunos escenarios de concurrencia no cubiertos por los recorridos automatizados nuevos. El informe distingue las pruebas realizadas.
