# Procedimiento: solicitudes de acceso y supresión (arts. 15 a 20 RGPD)

**BORRADOR para revisión por un abogado.** Solo hechos. Las cuestiones abiertas se marcan con [ABIERTO].

## Pasos

1. **Recibir y registrar** la solicitud (quién, cuándo, qué derecho) [ABIERTO: quién es responsable]. Responder en un mes (art. 12.3) [ABIERTO: prórroga].
2. **Comprobar la identidad** [ABIERTO: cómo; por ejemplo devolviendo la llamada al número por el que se pregunta]. Ringbook asocia los datos solo al número de teléfono, así que quien solicita debe indicarlo.
3. **Escritorio del personal, Privacidad** (rol admin): introducir el número.
4. **Acceso / portabilidad:** *Exportar como JSON* (con grabaciones si se desea). El archivo es la respuesta a los arts. 15 y 20 y queda en el registro de auditoría.
5. **Supresión:** *Borrar*, tras confirmar. Marque *Borrar también las reservas del libro de trabajos* solo si ya no hay motivo para conservarlas (facturas, garantías, impuestos) [ABIERTO: obligaciones de conservación del negocio].
6. **Responder** a quien solicita, con el archivo o la confirmación, y anotar la fecha. Conservar el registro de solicitudes, sin los datos, durante [ABIERTO: plazo].

## Qué abarca una solicitud

Una solicitud para un número de teléfono encuentra cada llamada en la que el número era el de quien llamaba o el número de contacto que dio. Abarca:

- llamadas, incluidos los avisos de llamada pendiente por llamadas perdidas, mensajes de voz (grabación y transcripción), notas de que alguien rechazó la grabación y llamadas ignoradas como spam (solo se guardan hora, duración y número);
- grabaciones, transcripciones, clasificación, datos extraídos, resúmenes, idioma, el historial de estados, quién cambió qué;
- registros de avisos y de entrega de esas llamadas (los avisos nunca llevaron el número ni texto de transcripciones);
- el cliente, las reservas y las notas privadas del libro de trabajos, incluido un cliente guardado con otro número distinto del de la llamada (se encuentra a través de las reservas de las llamadas encontradas);
- llamadas sin terminar que esperan en la cola de Twilio.

La exportación contiene todo eso. El borrado lo elimina, con los archivos de grabación, y escribe una entrada de auditoría que solo guarda un hash con clave del número (así el borrado puede demostrarse más tarde sin conservar el número). Las reservas se quedan si la casilla no está marcada.

## Qué no abarca

- **Copias de seguridad.** Los datos borrados pueden permanecer en copias hasta 30 días por defecto. Lleve fuera de Ringbook una lista de las solicitudes de supresión recibidas en ese periodo (fecha y número) y repítalas tras cualquier restauración antes de que el servicio vuelva a atender llamadas (`docs/operations.md`).
- **Twilio.** Las grabaciones se borran en Twilio cuando Ringbook las tiene (por defecto); los registros de llamadas en Twilio siguen la conservación de Twilio [ABIERTO: ajustes de la consola de Twilio y adenda de encargo].
- **Registro de auditoría.** Las entradas sobre accesos anteriores a una llamada borrada conservan el id de llamada y los nombres de campo, sin datos personales; las entradas sobre el borrado conservan el hash.
- **Correo y chat.** Los avisos enviados al personal llevan solo el motivo y un enlace, nunca el número ni texto de transcripciones.
- **Otros sistemas.** Las reservas enviadas a un destino webhook las guarda ese sistema [ABIERTO: CRM del negocio].
- **Cuentas del personal.** Solicitudes de empleados sobre los datos de su cuenta: pedir al admin que borre la cuenta (`python -m ringbook.users delete`); su voz en grabaciones solo se encuentra por número [ABIERTO].

## Oposición y limitación

Quien llama puede rechazar la grabación al comienzo de cada llamada. El personal puede descartar una llamada para que no se siga procesando. Retirada del consentimiento después de la llamada: tratar como solicitud de supresión de la grabación [ABIERTO].
