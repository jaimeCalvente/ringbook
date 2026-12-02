# Evaluación de impacto relativa a la protección de datos (art. 35 RGPD)

**BORRADOR para revisión por un abogado.** Solo hechos. Las cuestiones abiertas se marcan con [ABIERTO]. Objeto: grabación de llamadas profesionales con extracción automática de datos de reserva (Ringbook).

## 1. Descripción del tratamiento

**Flujo.** El negocio desvía las llamadas a un número de Twilio. Twilio reproduce un mensaje automático que pide a quien llama que pulse 1 para ser grabado. Quien pulsa 1 se conecta con los teléfonos del personal con una grabación de dos canales (quien llama en uno, el personal en el otro); los demás se conectan sin grabación y el personal recibe en la bandeja una nota de que la persona rechazó. Si nadie contesta, quien llama oye un mensaje automático de buzón de voz y puede dejar un mensaje; el personal recibe siempre un aviso de llamada pendiente. Tras la llamada Ringbook descarga la grabación, la borra en Twilio, la cifra, transcribe cada canal, detecta el idioma, clasifica la llamada, extrae datos de reserva (nombre, teléfono, cita, servicio, etc.) con las palabras de las que proceden, comprueba cada valor con la transcripción en el código y después crea una reserva (solo si cada valor obligatorio está confirmado por ambas partes en la llamada) o deja la llamada en la bandeja con el motivo. El personal ve, corrige y reserva desde la bandeja.

**Datos.** Número de teléfono, voz, transcripción, nombre, dirección, cita, datos sobre la solicitud, idioma, resumen (en tres idiomas), registros de avisos y de entrega, registro de auditoría. Empleados que atienden: voz y palabras. Véase `01-avv.md`, apartado 4.

**Finalidades.** Anotar correctamente solicitudes y citas; no perder llamadas perdidas; prueba de lo acordado. Sin elaboración de perfiles, sin puntuación de quien llama ni del personal, sin publicidad.

**Conservación.** Por perfil (tabla en `03-tom.md`): grabaciones en horas, transcripciones en días, registros de llamadas en días, libro de trabajos en días tras la cita. Copias de seguridad 30 días por defecto.

**Destinatarios y encargados.** `02-subprocessors.md`. Con enrutado `local_only` ningún dato de llamadas sale del servidor.

## 2. Necesidad y proporcionalidad

| Cuestión | Hechos |
| --- | --- |
| Base jurídica de la grabación | Consentimiento dado pulsando una tecla tras un mensaje automático (art. 6.1.a); [ABIERTO: si el art. 6.1.b o f puede sostener la transcripción y los datos de reserva sin la grabación y cómo debe justificarlo cada perfil] |
| Transparencia | El mensaje automático nombra el negocio y dice que se graba y por qué; más información (responsable, finalidades, conservación, derechos) está en el texto de privacidad, `07-website-privacy.md` [ABIERTO: si la primera capa necesita más] |
| Minimización | Un valor solo se acepta si sus palabras citadas están en la transcripción; el spam y las llamadas muy cortas se borran de inmediato; los avisos no llevan texto de transcripciones ni número |
| Exactitud | Comprobación de pruebas en el código; una reserva necesita el acuerdo de ambas partes; el personal corrige valores a mano y el cambio queda registrado |
| Limitación del plazo | Plazos cortos y propios de cada perfil, ejecutados cada hora; copias 30 días [ABIERTO: si 30 días es aceptable para grabaciones ya borradas] |
| Derechos de los interesados | Exportación y borrado por número en el escritorio del personal (`08-dsar-procedure.md`); quien llama puede rechazar la grabación y ser atendido igualmente |
| Encargados | Plantilla de contrato `01-avv.md`; subencargados `02-subprocessors.md` |

## 3. Riesgos y medidas

Probabilidad y gravedad: [ABIERTO: a valorar por el responsable con el delegado de protección de datos].

| Riesgo | Medidas en el software | Cuestión pendiente |
| --- | --- | --- |
| Acceso no autorizado a grabaciones, transcripciones y números | Cifrado en reposo, roles, bloqueo, registro de auditoría, TLS (`03-tom.md`) | [ABIERTO] derechos de acceso de los administradores del proveedor de alojamiento |
| Grabación sin acuerdo | La grabación empieza solo tras pulsar la tecla; el rechazo se respeta y se anota; el personal no puede iniciar una grabación | [ABIERTO] quien calla se considera que no acepta |
| Reserva errónea por un valor mal entendido o inventado | Comprobaciones en el código, confirmación de ambas partes, lo dudoso va al personal; conjuntos de evaluación sin reservas falsas | [ABIERTO] tasa de error aceptable para un piloto |
| Conversaciones de empleados grabadas | Hoja informativa `06-staff-information.md`; sin puntuación del personal | [ABIERTO] acuerdo con los representantes, consentimiento u otra base para los empleados |
| Conservación demasiado larga | Borrado cada hora según el perfil; borrado seguro | [ABIERTO] copias de seguridad |
| Transferencia a un proveedor de modelos | `local_only` por defecto; servidores nombrados solo con `allowlist` | [ABIERTO] país y base por servidor |
| SMS o mensajes de buzón engañosos | Todo texto automático dice que es automático; los SMS a quien llama están desactivados por defecto | [ABIERTO] redacción y base para los SMS |
| Pérdida de datos o de servicio | Pasos persistentes, copia nocturna, simulacro de restauración | [ABIERTO] tiempo de recuperación |

## 4. Resultado

Riesgo residual y decisión sobre la consulta previa (art. 36): [ABIERTO]. Revisado por [ABIERTO], fecha [ABIERTO].

## 5. Categorías especiales: datos de salud (perfil de clínica dental)

**Hechos.** El perfil de Valencia es para una clínica dental. Las llamadas pueden revelar información de salud (dolor, tratamiento, el estado de un familiar). El perfil solo graba con consentimiento pulsando una tecla; conserva grabaciones 24 horas, transcripciones 7 días y registros de llamadas 90 días (véase `03-tom.md`); enruta los modelos solo `local_only`; y deja cada pregunta sobre tratamientos (`treatment_question`) en la bandeja del personal en lugar de responderla. Una reserva guarda un motivo de una lista fija (revisión, limpieza, dolor, ortodoncia) y notas libres dadas por quien llama.

**Cuestiones abiertas para el abogado.**
- Art. 9 RGPD: ¿es el consentimiento por tecla un «consentimiento explícito» (art. 9.2.a), o se aplica el art. 9.2.h con el 9.3 a la reserva y la asistencia? [ABIERTO]
- Alemania, si una consulta alemana usara el perfil dental: el §203 StGB (violación de secretos privados) alcanza a médicos, dentistas y abogados; los proveedores que colaboran deben quedar obligados al secreto (§203, apartados 3 y 4). ¿Qué debe decir el compromiso del encargado? [ABIERTO] Lo mismo vale para el perfil del despacho de Hamburgo (abogados, §203 StGB, secreto profesional).
- España: LOPDGDD (Ley Orgánica 3/2018) y las normas sobre la historia clínica (Ley 41/2002); ¿es obligatoria aquí una evaluación de impacto y qué documentación debe llevar la clínica? [ABIERTO]
- ¿Forman las grabaciones de llamadas de pacientes parte de la historia clínica? [ABIERTO]
- ¿Debe el perfil dental grabar o solo conservar la reserva? [ABIERTO]
