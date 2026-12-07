# Plantillas de horarios

En **Equipo → Plantillas laborales** crea, edita, duplica o archiva una plantilla. Cada día admite varios turnos y cada turno admite varios descansos. Los días omitidos quedan libres. Desde **Horarios laborales → Aplicar o copiar horarios** elige plantilla, copia de otro empleado o turnos manuales. Selecciona la sucursal, empleados y fecha inicial y final. Para copiar un día a varios destinos elige un día de origen y marca sus destinos. La semana de origen comienza en lunes.

La vista previa muestra turnos afectados, registros resultantes y conflictos. Solo se aplica un período a partir del día siguiente en la zona horaria de la sucursal. Sustituir divide la vigencia previa en los tramos anterior y posterior al período. La edición de un turno futuro desde la semana puede quitarlo o sustituirlo localmente sin eliminar otros turnos del día. El servidor revisa permisos y vínculos, valida todo el lote y compara la huella de confirmación en una transacción. Ante un 409, genera una vista previa nueva.

Las fechas de vigencia incluyen sus extremos. Las horas locales se tratan como intervalos semiabiertos. La vista semanal permite revisar turnos pasados. Los motivos de ausencias permanecen sujetos a sus permisos.
