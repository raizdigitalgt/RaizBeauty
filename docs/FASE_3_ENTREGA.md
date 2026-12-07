# Fase 3 · Administración operativa del salón

## Alcance implementado

El panel del salón conecta categorías, catálogo, variantes, complementos, paquetes, personal, horarios, CRM, recursos, multimedia, galería, materiales y comisiones con FastAPI y SQLite. El portal público muestra el catálogo autorizado; la disponibilidad es preliminar. Se conservan Dark Beauty y los mecanismos de autorización y cuotas existentes.

Los cambios de backend están en `backend/app/modules/operations`, la interfaz en `frontend/src/features/operations` y el respaldo por bloques en `backend/app/modules/backups`. La migración `0007_operational_salon.py` agrega 14 entidades. Los detalles se distribuyen en las guías de [servicios](CATALOGO_SERVICIOS.md), [personal](ESPECIALISTAS.md), [horarios](HORARIOS_DISPONIBILIDAD.md), [clientes](CLIENTES_CRM.md), [privacidad](PRIVACIDAD_CLIENTES.md), [recursos](RECURSOS_ESTACIONES.md), [multimedia](MULTIMEDIA_GALERIA.md), [materiales](MATERIALES_SERVICIOS.md), [comisiones](REGLAS_COMISIONES.md) y [portal](PORTAL_PUBLICO.md).

## Migración y ejecución

En `backend`, con el Python del entorno virtual:

```powershell
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m app.cli seed
python -m alembic check
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

En terminales separadas inicia `npm.cmd run dev` desde `frontend` y `python -m app.modules.automation.worker` desde `backend`. El comando `python -m app.cli demo` prepara Bella Studio y Glamour Nails con las cuentas existentes y los datos operativos ficticios. El seed operativo de demostración es idempotente y se ejecuta por separado del catálogo normal.

Los permisos operativos se agregan a los roles propietarios y administradores. El catálogo marca como implementadas las funcionalidades existentes de Fase 3. Las versiones históricas de planes se conservan. Si a un contrato personalizado le falta una clave, publica una versión que la incluya y registra el cambio de plan explícitamente desde Superadmin.

## Respaldos

El nuevo formato comprime y cifra por bloques una copia consistente de SQLite. La verificación autentica el archivo antes de interpretar su contenido y comprueba el manifiesto, la revisión y la integridad de la base. La mayor base restaurada durante la verificación midió **143.945.728 bytes** (137,28 MiB), con 136 MiB de datos sintéticos. También se restauró una copia de formato anterior, se rechazó una etiqueta de autenticación alterada y se comprobó la falta de espacio con un fallo simulado. [Procedimiento de respaldo](RESPALDOS_RESTAURACION.md)

## Verificaciones

| Verificación | Resultado |
| --- | --- |
| Pytest | 67 aprobadas, 0 fallidas. Se conservaron las 56 anteriores |
| Coverage.py | 90,70 % de líneas y ramas |
| Playwright | 12 aprobadas, 0 fallidas. Se conservaron los 9 recorridos anteriores |
| Ruff, ESLint, TypeScript y Prettier | Aprobados |
| Compilación de producción | Aprobada con Next.js 16.5.0 |

- `alembic check` pasó después de migrar una copia existente a `0007`. Se verificaron doce conteos, todas las versiones comerciales y la integridad referencial.
- OpenAPI contiene 268 operaciones. [Rutas operativas](API.md#operación-del-salón)
- Pytest verifica disponibilidad, turnos y descansos, aislamiento por negocio y por sucursal, visibilidad pública, consentimientos, cálculos exactos, uso de multimedia y respaldo cifrado.
- Las verificaciones se ejecutaron en Windows. SMTP, cuando se ejercitó, usó el transporte simulado del entorno de pruebas.

## Limitaciones

- La API admite listas completas de turnos, plantillas y variantes permitidas. La interfaz permite añadir turnos y descansos, pero todavía requiere usar la API para administrar plantillas, copiar turnos y editar algunas relaciones avanzadas de paquetes, especialidades y álbumes. Las tablas de operación usan los componentes compartidos de Dark Beauty. Quedan pendientes una vista de tarjetas avanzada para especialistas y un calendario de disponibilidad interactivo.
- Los tipos de empleado, orígenes y etiquetas se registran como valores configurables en los formularios. Queda pendiente su administración como catálogos independientes. El dashboard muestra indicadores, clientes recientes, horarios y avisos existentes. Aún no muestra una sección propia de ausencias programadas.
- La disponibilidad comprueba los bloqueos actuales y requiere intervalos suficientes. Quedan pendientes los casos de ambigüedad de hora local alrededor de algunos cambios de zona y las pruebas de carga con muchos registros. El diseño actual filtra algunas listas de ámbito del negocio antes de paginarlas en memoria.
- La compatibilidad de respaldo probada abarca el tamaño indicado. Linux, Docker y SMTP real requieren una ejecución independiente.

## Preparación de la Fase 4

Reutiliza los estimadores de servicio, materiales y comisión, el alcance de sucursal y los intervalos del motor de disponibilidad. Antes de confirmar citas, integra citas existentes, capacidad operativa, retenciones temporales y una comprobación final de concurrencia. Valida el volumen real de archivos y la restauración de una copia representativa antes del despliegue.
