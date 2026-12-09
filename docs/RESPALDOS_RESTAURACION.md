# Respaldos y restauración aislada

En revisión 0013, verifica las tablas de autorizaciones, ajustes y adjuntos financieros en la copia restaurada. Ejecuta el diagnóstico de solo lectura y `PRAGMA foreign_key_check`. [Conciliación financiera](CONCILIACION_FINANCIERA.md)

La revisión 0012 incluye el libro de caja, catálogo comercial, cuentas, pagos, comprobantes, conciliaciones, devoluciones y liquidaciones. Sus archivos privados se incluyen en la base restaurada. Antes de volver a operar con una copia, concilia cobros y devoluciones registrados por el salón después del punto de restauración.

Las revisiones 0010 y 0011 añaden señales y comunicaciones de agenda. La copia incluye sus secuencias, estados y vencimientos. Mantén detenido el worker sobre una copia restaurada hasta conciliar los mensajes con el proveedor, en especial los que se encontraban arrendados durante el respaldo.

La revisión 0009 incluye citas, servicios históricos, ocupaciones, eventos, anticipos, comprobantes privados y vencimientos. Una retención restaurada solo puede reservar capacidad antes de su vencimiento UTC original. Los backups restaurados incluyen la deduplicación persistida en su fecha de corte. Reconciliar entregas externas posteriores antes de activar el worker sobre una restauración.

Define `BACKUP_DIR` fuera del repositorio y fuera de directorios publicados. Restringe el acceso al usuario del servicio. En Windows, aplica permisos del sistema de archivos al directorio. En **Superadmin → Respaldos** puedes crear, verificar y descargar un respaldo autorizado. La descarga solicita contraseña actual y, si está habilitado, un factor TOTP o código de recuperación.

El servicio crea una copia consistente mediante la API de respaldo de SQLite. La base incorpora comprobantes y adjuntos privados. Los logotipos referenciados por URL conservan su referencia. El archivo cifrado incluye manifiesto, revisión Alembic, tamaño y SHA-256. La verificación valida el cifrado, el manifiesto y `integrity_check` y `foreign_key_check` de SQLite. Un respaldo global contiene varios tenants.

Conserva la versión de la aplicación y la clave `SECRET_KEY` en el gestor de secretos de la organización, separados del archivo. La verificación admite revisiones conocidas y la restauración conserva su revisión. Aplica las migraciones a la copia aislada antes de usarla con una versión más reciente.

El formato `raiz-sqlite-v2` utiliza cifrado autenticado AES-256-GCM mediante `cryptography`, un nonce aleatorio y autenticación completa antes de extraer el ZIP. Procesa la compresión, el SHA-256 y el cifrado en disco por bloques. `BACKUP_LIMIT_MIB` fija el máximo de la base sin comprimir, con 1024 MiB como valor predeterminado. Se exige espacio libre para la copia, el ZIP y el cifrado. Se conserva compatibilidad de lectura con el respaldo original Fernet de hasta 128 MiB. La prueba principal restauró más de 137 MiB de SQLite. Los tamaños mayores requieren validación propia.

## Ensayo con CLI

Desde `backend`, ejecuta lo siguiente con un identificador existente y una carpeta que aún no exista.

```powershell
..\.venv\Scripts\python.exe -m app.cli restore-backup --id UUID --output C:\RaizBeauty-Privado\ensayo-nuevo
```

El comando escribe `restored.sqlite3` y registra la verificación. La base activa conserva su ruta. La copia restaurada queda descifrada en el directorio aislado. Para una futura sustitución de producción, usa una ventana de mantenimiento, genera primero un respaldo actualizado y verifica la restauración aislada.

Desde **Configuración → Mantenimiento** puede habilitarse un respaldo diario y fijarse su retención. La eliminación autorizada conserva metadatos y auditoría.


## Inventario y restauración aislada

El respaldo SQLite incluye las entidades de inventario y la revisión de Alembic. Tras restaurar en un directorio aislado, comprueba `PRAGMA integrity_check`, `PRAGMA foreign_key_check` y ejecuta los diagnósticos financieros y de inventario apuntando a la copia restaurada.

La revisión `0017_inventory_close` agrega un índice de consulta. Comprueba integridad y referencias en la copia restaurada, y compara cantidades y costos firmados con los originales.
