# Aviso y consentimiento de grabación: notas

**BORRADOR para revisión por un abogado.** Solo hechos. Las cuestiones abiertas se marcan con [ABIERTO].

## Qué hace Ringbook

- Por defecto (`consent_first`): quien llama oye un mensaje automático y acepta pulsando 1. Cualquier otra tecla, o el silencio, conecta la llamada **sin** grabar; se oye un aviso breve de que no se grabará; el personal recibe una nota en la bandeja («Quien llamaba se opuso a la grabación» o «no aceptó»). Un perfil puede elegir `press_to_decline` (pulsar 2 rechaza, cualquier otra cosa graba) [ABIERTO: si este estilo es admisible].
- `announce` (aviso y luego grabación) existe, pero ningún perfil incluido lo usa, porque Ringbook no puede oír una oposición dicha al personal.
- La grabación es de dos canales; el lado del empleado también se graba (`06-staff-information.md`).
- Toda la redacción está en el perfil, por idioma (alemán, inglés, español); el primer aviso se reproduce en el idioma del prefijo del país de quien llama si el perfil lo ofrece, y si no en el primer idioma del perfil.
- Cada texto dice que es un mensaje automático (comprobado con una prueba).

## Alemania: §201 StGB

El §201 StGB protege la confidencialidad de la palabra hablada; grabar exige el consentimiento de los interlocutores. Hechos del diseño: el consentimiento se pide antes de grabar nada; la grabación empieza al contestar, en el tramo hacia el personal; un rechazo se respeta. Cuestiones: [ABIERTO] si basta pulsar una tecla tras el mensaje automático como consentimiento de quien llama; [ABIERTO] cómo se obtiene y documenta el consentimiento del empleado que contesta; [ABIERTO] si el aviso debe nombrar en la primera capa las finalidades y al responsable, y de qué forma (art. 13 RGPD); [ABIERTO] si es admisible que el silencio lleve a «no grabar» y si puede usarse a la inversa `press_to_decline`; [ABIERTO] buzón de voz: si el aviso debe decir que el mensaje se graba (dice que el mensaje se guarda y se traslada).

## España: AEPD

La referencia son las indicaciones de la AEPD sobre información (capas: un primer mensaje breve y la información completa en otro lugar) y sobre la grabación de llamadas. Hechos: el primer mensaje nombra el negocio, dice que la llamada se grabaría y que quien llama puede rechazar, y el texto de privacidad (`07-website-privacy.md`) ofrece la segunda capa. Cuestiones: [ABIERTO] redacción de la primera capa en español; [ABIERTO] si el consentimiento por tecla es válido en llamadas relacionadas con la salud de la clínica dental; [ABIERTO] información sobre la conservación; [ABIERTO] derechos de los empleados en España.

## Los textos que usan hoy los perfiles

Estos bloques se generan a partir de los perfiles (`python -m ringbook.legal --write`) y una prueba comprueba que coinciden.

<!-- generated:notice -->
#### Kühn Hausgeräteservice

- **Grabación:** solo con consentimiento (pulsar 1)

**Aviso de consentimiento**

> Le damos la bienvenida a Kühn Hausgeräteservice. Este es un mensaje automático. Nos gustaría grabar esta llamada para anotar correctamente su solicitud. Si está de acuerdo, pulse 1 ahora. Si no desea que se grabe, no pulse nada y le atenderemos sin grabar la llamada.

**Aviso si quien llama rechaza**

> Mensaje automático: esta llamada no se grabará. Le pasamos ahora con Kühn Hausgeräteservice.

**Aviso del buzón de voz**

> Este es un mensaje automático. Lo sentimos, ahora mismo no hay nadie disponible. Después de la señal, diga su nombre, su teléfono y el motivo de su llamada. Su mensaje se guardará y se lo haremos llegar a Kühn Hausgeräteservice, que le devolverá la llamada.

**SMS con enlace de reserva (desactivado)**

> Mensaje automático de Kühn Hausgeräteservice: hemos perdido su llamada. Puede reservar una cita en línea aquí:

**SMS tras mensaje de voz (desactivado)**

> Mensaje automático de Kühn Hausgeräteservice: gracias por su mensaje, le devolveremos la llamada.

#### Clínica Dental Marqués Soler

- **Grabación:** solo con consentimiento (pulsar 1)

**Aviso de consentimiento**

> Le damos la bienvenida a Clínica Dental Marqués Soler. Este es un mensaje automático. Nos gustaría grabar esta llamada para anotar correctamente su solicitud. Si está de acuerdo, pulse 1 ahora. Si no desea que se grabe, no pulse nada y le atenderemos sin grabar la llamada.

**Aviso si quien llama rechaza**

> Mensaje automático: esta llamada no se grabará. Le pasamos ahora con Clínica Dental Marqués Soler.

**Aviso del buzón de voz**

> Este es un mensaje automático. Lo sentimos, ahora mismo no hay nadie disponible. Después de la señal, diga su nombre, su teléfono y el motivo de su llamada. Su mensaje se guardará y se lo haremos llegar a Clínica Dental Marqués Soler, que le devolverá la llamada.

**SMS con enlace de reserva (desactivado)**

> Mensaje automático de Clínica Dental Marqués Soler: hemos perdido su llamada. Puede reservar una cita en línea aquí:

**SMS tras mensaje de voz (desactivado)**

> Mensaje automático de Clínica Dental Marqués Soler: gracias por su mensaje, le devolveremos la llamada.

#### Whitlock Hair

- **Grabación:** solo con consentimiento (pulsar 1)

**Aviso de consentimiento**

> Le damos la bienvenida a Whitlock Hair. Este es un mensaje automático. Nos gustaría grabar esta llamada para anotar correctamente su solicitud. Si está de acuerdo, pulse 1 ahora. Si no desea que se grabe, no pulse nada y le atenderemos sin grabar la llamada.

**Aviso si quien llama rechaza**

> Mensaje automático: esta llamada no se grabará. Le pasamos ahora con Whitlock Hair.

**Aviso del buzón de voz**

> Este es un mensaje automático. Lo sentimos, ahora mismo no hay nadie disponible. Después de la señal, diga su nombre, su teléfono y el motivo de su llamada. Su mensaje se guardará y se lo haremos llegar a Whitlock Hair, que le devolverá la llamada.

**SMS con enlace de reserva (desactivado)**

> Mensaje automático de Whitlock Hair: hemos perdido su llamada. Puede reservar una cita en línea aquí:

**SMS tras mensaje de voz (desactivado)**

> Mensaje automático de Whitlock Hair: gracias por su mensaje, le devolveremos la llamada.

#### Kanzlei Albers Voss

- **Grabación:** solo con consentimiento (pulsar 1)

**Aviso de consentimiento**

> Le damos la bienvenida a Kanzlei Albers Voss. Este es un mensaje automático. Nos gustaría grabar esta llamada para anotar correctamente su solicitud. Si está de acuerdo, pulse 1 ahora. Si no desea que se grabe, no pulse nada y le atenderemos sin grabar la llamada.

**Aviso si quien llama rechaza**

> Mensaje automático: esta llamada no se grabará. Le pasamos ahora con Kanzlei Albers Voss.

**Aviso del buzón de voz**

> Este es un mensaje automático. Lo sentimos, ahora mismo no hay nadie disponible. Después de la señal, diga su nombre, su teléfono y el motivo de su llamada. Su mensaje se guardará y se lo haremos llegar a Kanzlei Albers Voss, que le devolverá la llamada.

**SMS con enlace de reserva (desactivado)**

> Mensaje automático de Kanzlei Albers Voss: hemos perdido su llamada. Puede reservar una cita en línea aquí:

**SMS tras mensaje de voz (desactivado)**

> Mensaje automático de Kanzlei Albers Voss: gracias por su mensaje, le devolveremos la llamada.

#### Hollweg Verpackungsmaschinen

- **Grabación:** solo con consentimiento (pulsar 1)

**Aviso de consentimiento**

> Le atiende el servicio técnico de Hollweg Verpackungsmaschinen. Este es un mensaje automático. Si hay personas heridas o hay fuego, cuelgue y llame primero al 112. Nos gustaría grabar esta llamada para anotar correctamente su aviso. Si está de acuerdo, pulse 1 ahora. Si no, permanezca en línea.

**Aviso si quien llama rechaza**

> Mensaje automático: esta llamada no se grabará. Le pasamos ahora con Hollweg Verpackungsmaschinen.

**Aviso del buzón de voz**

> Este es un mensaje automático. Lo sentimos, ahora mismo no hay nadie disponible. Si hay personas heridas o hay fuego, llame primero al 112. Después de la señal, diga su nombre, su empresa, su número de cliente, el número de serie de la máquina, el código de error y si la producción está parada. Su mensaje se guardará y se lo pasaremos al técnico de guardia.

**SMS con enlace de reserva (desactivado)**

> Mensaje automático del servicio Hollweg: hemos perdido su llamada. Puede enviar un aviso aquí:

**SMS tras mensaje de voz (desactivado)**

> Mensaje automático del servicio Hollweg: gracias por su aviso, se ha enviado al técnico de guardia.

**Tecla de urgencia (línea de servicio)**

> Si la producción está parada o hay un riesgo para la seguridad, pulse 9 ahora. Si no, permanezca en línea.
<!-- /generated:notice -->
