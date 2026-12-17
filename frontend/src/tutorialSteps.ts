import type { Role } from './domain';

export type TourStep = {
  title: string;
  text: string;
  targets: string[];
  page?: string;
};

function step(title: string, text: string, targets: string, page?: string): TourStep {
  return { title, text, targets: targets.split('|'), page };
}

const account = step('Mi cuenta', 'Desde el menú, abre Mi cuenta para consultar tu rol y copiar el identificador de tu sesión.', '[data-tour-dialog="account"]|[data-tour="account"]|.menu-toggle');
const help = step('Centro de ayuda', 'Desde el menú, abre Centro de ayuda para consultar la guía de tu perfil y las preguntas frecuentes.', '[data-tour-dialog="help"]|[data-tour="help"]|.menu-toggle');
const activity = step('Avisos', 'La campana muestra cuántos expedientes esperan una acción tuya desde la última vez que la abriste. Pulsa Abrir en un aviso para ir directamente al expediente.', '[data-tour-dialog="updates"]|[data-tour="updates"]');
const signOut = step('Cerrar sesión', 'Usa el botón de tu perfil cuando hayas terminado de trabajar.', '[data-tour="logout"]');

export const loginSteps: TourStep[] = [
  step('Escribe tu usuario', 'Introduce el usuario asignado a tu cuenta. El portal identifica tu rol al ingresar.', '#login-identity'),
  step('Escribe tu contraseña', 'Puedes usar el icono del ojo para comprobar lo que escribiste.', '.password-wrap'),
  step('Accede al portal', 'Pulsa Iniciar sesión. Si la guía sigue abierta, continuará con el recorrido de tu rol.', '.login-submit'),
];

export const roleSteps: Record<Role, TourStep[]> = {
  estudiante: [
    step('Tu resumen', 'Consulta el estado de tu trámite, el avance y el siguiente paso. Si tienes varias solicitudes, selecciona cuál quieres ver.', '#case-picker|.next-step-banner|.empty-state', 'Resumen'),
    step('Pide tu título', 'Pulsa Nueva solicitud para elegir tu carrera. Envía la solicitud cuando estés listo para iniciar el trámite.', '[data-tour="request-form"]|[data-tour="new-request"]', 'Resumen'),
    step('Revisa tu solicitud', 'Aquí ves el ID de tu petición y su estado. Si aparece un impedimento, corrígelo y usa Ya lo corregí, reenviar.', '.impediment|.detail-top|.empty-state', 'Mi solicitud'),
    step('Consulta el avance', 'Sigue las etapas del trámite. Durante la legalización puedes abrir e imprimir la copia provisional con su marca.', '.provisional-banner|.vertical-timeline|.empty-state', 'Mi solicitud'),
    step('Agenda o cambia el retiro', 'Cuando el título esté listo, selecciona un turno. Si ya tenías uno y necesitas cambiarlo o cancelarlo, indica el motivo antes de confirmar.', '[data-tour="booking"]|.calendar-card|.empty-state', 'Agendar retiro'),
    activity, account, help, signOut,
  ],
  director: [
    step('Expedientes asignados', 'Revisa las solicitudes de tus carreras. Si la lista está vacía, pide a la UAR que confirme tu asignación en el catálogo de carreras.', '[data-tour="director-cases"]', 'Resumen'),
    step('Registra la revisión curricular', 'Abre Ver expediente y revisa la malla, sus créditos y los requisitos. Si falta algo, registra un impedimento con instrucciones para el estudiante.', '[data-tour="director-review"]|[data-tour="director-cases"] tbody button|[data-tour="director-cases"]', 'Resumen'),
    activity, account, help, signOut,
  ],
  uar: [
    step('Resumen de gestión', 'Aquí ves los expedientes activos, las revisiones pendientes y los turnos disponibles.', '.metric-grid', 'Resumen'),
    step('Busca un expediente', 'La lista muestra primero lo que espera a la UAR; usa Todos para ver el resto. Busca por ID, estudiante o carrera y pulsa Ver expediente para abrir su detalle.', '.search-box|.summary-card', 'Expedientes'),
    step('Revisa o asigna un director', 'Si la carrera no tiene director, elígelo de la lista de cuentas con ese rol. Después de la aprobación curricular, abre el expediente y coteja los documentos de la lista antes de aprobar la revisión UAR.', '[data-tour="uar-case-detail"]|.table-wrap tbody button|.search-box', 'Expedientes'),
    step('Consulta los archivos', 'En un expediente abierto, la sección Archivos cargados en el portal muestra lo que se subió al portal. Puedes descargar archivos o verificar una firma registrada. Durante la legalización copia el ID de la petición para SENESCYT y, si hace falta, adjunta documentos institucionales.', '.documents-panel|.table-wrap tbody button|.search-box', 'Expedientes'),
    step('Confirma la disponibilidad', 'Cuando la resolución válida deje la petición pendiente de confirmación, pulsa Confirmar título listo. Antes de confirmar verás si hay turnos publicados para que el estudiante agende.', '[data-tour="confirm-title"]|.table-wrap tbody button|.search-box', 'Expedientes'),
    step('Publica un turno', 'Elige fecha, hora y sede para publicar un cupo. Consulta los cupos disponibles debajo.', '[data-tour="publish-slot"]', 'Agenda'),
    step('Registra la entrega', 'Abre una entrega pendiente. Comprueba la identidad y, para un familiar, la autorización. Puedes registrar un rechazo motivado, cancelar el turno o, si ya pasó la hora, registrar la inasistencia.', '[data-tour="delivery-form"]|[data-tour="certificate"]|.uar-detail|.summary-card', 'Entregas'),
    step('Registra o actualiza una sede', 'Indica el nombre, la ubicación, la zona horaria y el horario en el que se atienden retiros.', '[data-tour="site"]', 'Calendario y sedes'),
    step('Bloquea un día de atención', 'Indica la sede, la fecha y el motivo. Antes de confirmar verás cuántos turnos reservados se cancelarán; los estudiantes verán el motivo en su solicitud.', '[data-tour="closure"]', 'Calendario y sedes'),
    step('Prepara el calendario anual', 'Crea un borrador con el año, la fuente y los feriados. Sin un calendario publicado, solo se admiten turnos en los años con feriados nacionales de respaldo.', '[data-tour="calendar-draft"]', 'Calendario y sedes'),
    step('Publica la versión', 'Elige el borrador en la lista de versiones o revisa su identificador, y confirma la publicación.', '[data-tour="calendar-publish"]', 'Calendario y sedes'),
    step('Mantén el catálogo de carreras', 'Elige una carrera de la lista para cambiar su estado CES o su director, o registra una nueva. Solo las vigentes o no vigentes habilitadas admiten solicitudes de título.', '[data-tour="careers"]', 'Carreras'),
    step('Consulta perfiles criptográficos', 'Consulta los perfiles registrados. La activación requiere una segunda cuenta UAR en PostgreSQL. Revisa el perfil antes de activar o revocar.', '[data-tour="crypto-list"]', 'Perfiles y verificación'),
    step('Crea un perfil', 'Selecciona los algoritmos y agrega el certificado público de la autoridad. Las reglas de revocación están en las opciones avanzadas.', '[data-tour="crypto-create"]', 'Perfiles y verificación'),
    step('Verifica contenido de prueba', 'Carga los perfiles de prueba, elige uno y compara el contenido con la huella SHA-256 esperada.', '[data-tour="crypto-verify"]', 'Perfiles y verificación'),
    step('Verifica la auditoría', 'Consulta la integridad de la cadena de eventos registrada por el servidor.', '[data-tour="audit"]', 'Auditoría'),
    step('Comprueba el servicio', 'Consulta el estado del backend y el modo en el que está funcionando.', '[data-tour="health"]', 'Auditoría'),
    activity, account, help, signOut,
  ],
  senescyt: [
    step('Identifica la petición', 'Pega el ID de la petición en legalización que te proporcionó la UAR.', '#resolution-case', 'Registrar resolución'),
    step('Adjunta la resolución', 'Selecciona el PDF de hasta 3 MB. El portal asigna automáticamente el tipo resolución.', '#resolution-file', 'Registrar resolución'),
    step('Añade la firma si se requiere', 'Si el sistema de firma generó un archivo adicional, abre esta sección y adjúntalo. En la demostración puedes enviar solo el PDF.', '[data-tour="resolution-signature"]', 'Registrar resolución'),
    step('Envía y consulta el resultado', 'Pulsa Enviar resolución y revisa el resultado devuelto por el servidor. Si queda pendiente de confirmación, la UAR continúa el trámite.', '[data-tour="resolution-receipt"]|[data-tour="resolution-submit"]', 'Registrar resolución'),
    account, help, signOut,
  ],
};
