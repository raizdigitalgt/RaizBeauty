# Respaldos y restauración aislada

Define `BACKUP_DIR` fuera del repositorio y fuera de directorios publicados. Restringe el acceso al usuario del servicio. En Windows, aplica permisos del sistema de archivos al directorio. En **Superadmin → Respaldos** puedes crear, verificar y descargar un respaldo autorizado. La descarga solicita contraseña actual y, si está habilitado, un factor TOTP o código de recuperación.

El servicio crea una copia consistente mediante la API de respaldo de SQLite. La base incorpora comprobantes y adjuntos privados. Los logotipos referenciados por URL conservan su referencia. El archivo cifrado incluye manifiesto, revisión Alembic, tamaño y SHA-256. La verificación valida el cifrado, el manifiesto y `integrity_check` y `foreign_key_check` de SQLite. Un respaldo global contiene varios tenants.

Conserva la versión de la aplicación y la clave `SECRET_KEY` en el gestor de secretos de la organización, separados del archivo. Una revisión diferente requiere recuperar esa versión del código antes de verificar y aplicar una migración posterior en una base aislada.

## Ensayo con CLI

Desde `backend`, ejecuta lo siguiente con un identificador existente y una carpeta que aún no exista.

```powershell
..\.venv\Scripts\python.exe -m app.cli restore-backup --id UUID --output C:\RaizBeauty-Privado\ensayo-nuevo
```

El comando escribe `restored.sqlite3` y registra la verificación. La base activa conserva su ruta. La copia restaurada queda descifrada en el directorio aislado. Para una futura sustitución de producción, usa una ventana de mantenimiento, genera primero un respaldo actualizado y verifica la restauración aislada.

Desde **Configuración → Mantenimiento** puede habilitarse un respaldo diario y fijarse su retención. La eliminación autorizada conserva metadatos y auditoría.

