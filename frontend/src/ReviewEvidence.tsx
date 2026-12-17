import type { ReviewEvidence } from './domain';

const academicLabels = { cumple: 'Cumple', pendiente: 'Tiene pendientes', sin_datos: 'Sin datos' };
const documentLabels = { disponible: 'Disponible', pendiente: 'Falta el documento', sin_datos: 'Sin datos' };

export function CurriculumEvidence({ evidence }: Readonly<{ evidence?: ReviewEvidence }>) {
  if (!evidence) return <p className="info-panel">Este expediente no tiene una malla cargada en el portal. Consulta la fuente académica antes de registrar tu decisión.</p>;
  const curriculum = evidence.curriculum;
  const total = curriculum?.courses.reduce((credits, course) => credits + course.credits, 0);
  const approved = curriculum?.courses.reduce((credits, course) => credits + (course.approved ? course.credits : 0), 0);
  const pendingCourses = curriculum?.courses.filter(course => !course.approved) ?? [];
  const pendingRequirements = curriculum?.requirements.filter(item => !item.fulfilled) ?? [];

  return <section className="info-panel review-evidence">
    <h4>Malla curricular</h4>
    <p>{evidence.source} · <strong>{academicLabels[evidence.academic_status]}</strong></p>
    {curriculum ? <>
      <p>Versión {curriculum.version} · <strong>{approved} de {total} créditos aprobados</strong></p>
      {(pendingCourses.length > 0 || pendingRequirements.length > 0) && <div className="curriculum-pending" role="note">
        <strong>Antes de aprobar: revisa lo que falta</strong>
        {pendingCourses.length > 0 && <p><b>Materias pendientes:</b> {pendingCourses.map(course => course.name).join(', ')}.</p>}
        {pendingRequirements.length > 0 && <p><b>Requisitos pendientes:</b> {pendingRequirements.map(item => item.name).join(', ')}.</p>}
      </div>}
      <div className="table-wrap"><table>
        <thead><tr><th scope="col">Asignatura</th><th scope="col">Créditos</th><th scope="col">Estado</th></tr></thead>
        <tbody>{curriculum.courses.map(course => <tr className={course.approved ? '' : 'curriculum-row-pending'} key={course.code}>
          <td><small>{course.code}</small> {course.name}</td><td>{course.credits}</td><td>{course.approved ? 'Aprobada' : <span className="curriculum-status-pending">Pendiente</span>}</td>
        </tr>)}</tbody>
      </table></div>
      <h5>Otros requisitos</h5>
      <ul className="curriculum-requirements">{curriculum.requirements.map(item => <li className={item.fulfilled ? '' : 'curriculum-item-pending'} key={item.name}><span>{item.name}</span><span className={item.fulfilled ? 'curriculum-status-done' : 'curriculum-status-pending'}>{item.fulfilled ? 'Cumplido' : 'Pendiente'}</span></li>)}</ul>
    </> : <p>La fuente académica aún no entregó la malla. Puedes registrar el impedimento con el motivo correspondiente.</p>}
  </section>;
}

export function DocumentChecklist({ evidence, checked, onChange, editable, busy }: Readonly<{
  evidence?: ReviewEvidence;
  checked: ReadonlySet<string>;
  onChange: (id: string, checked: boolean) => void;
  editable: boolean;
  busy: boolean;
}>) {
  if (!evidence?.documents) return <div className="info-panel">
    <h4>Documentos para revisar</h4>
    <p>Consulta en la fuente institucional los datos de identificación académica, el historial de créditos y el acta de finalización. El portal no tiene un registro documental de esta revisión.</p>
  </div>;
  return <fieldset className="info-panel review-evidence" disabled={busy}>
    <legend>Documentos para revisar</legend>
    <p>{evidence.source} · Revisión curricular: <strong>{academicLabels[evidence.academic_status]}</strong></p>
    {editable && <p>Marca cada documento después de cotejarlo. Si alguno falta, solicita una corrección.</p>}
    <ul className="review-documents">{evidence.documents.map(document => <li key={document.id}>
      {editable && document.status === 'disponible' ? <label>
        <input type="checkbox" checked={checked.has(document.id)} onChange={event => onChange(document.id, event.target.checked)}/> {document.label}
      </label> : <strong>{document.label}</strong>}
      <span>{documentLabels[document.status]} · {document.instruction}</span>
    </li>)}</ul>
  </fieldset>;
}
