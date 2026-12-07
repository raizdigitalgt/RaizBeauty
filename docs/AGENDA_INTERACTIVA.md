# Agenda interactiva

En `/app/agenda` se puede navegar por día, semana, mes, lista, especialista y recurso. La vista diaria muestra la jornada disponible por especialista. Las ventanas reflejan descansos, ausencias y cierres. La vista de mes utiliza conteos del servidor. La vista `/app/mi-agenda` se limita al perfil laboral vinculado a la sesión.

Arrastra una cita a otra columna o a una hora disponible. El formulario de reprogramación permite introducir la fecha, la hora y el especialista por teclado. El servidor valida la nueva ocupación antes de modificar la visualización. La agenda vuelve a consultar cada 12 segundos y se invalida después de las acciones locales.

El calendario utiliza React, controles HTML y CSS propios con la identidad Dark Beauty. Los selectores consultan el servidor y permiten buscar y paginar con identificadores estables.
