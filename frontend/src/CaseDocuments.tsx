import { type Call, pdfPayload, readSignature } from './api';
import { ActionForm } from './AdminView';
import type { CaseData, CaseDocument } from './domain';

const kinds = {
  certificado: 'Certificado', libro: 'Libro', acta: 'Acta', nomina: 'Nómina',
  resolucion: 'Resolución', constancia_entrega: 'Constancia de entrega',
};

const labelFor = (document: CaseDocument) => kinds[document.kind as keyof typeof kinds] ?? document.kind;
type Verification = { verification: { status: string; reason?: string } };
type Download = (caseId: string, documentId: string, name: string) => Promise<void>;

export function CaseDocuments({ data, call, download, downloadProvisional, reload }: Readonly<{
  data: CaseData; call: Call; download: Download; reload: () => Promise<void>;
  downloadProvisional: (caseId: string) => Promise<void>;
}>) {
  const documents = [...(data.documents ?? [])];
  const certificate = data.delivery_certificate;
  if (certificate && !documents.some(document => document.id === certificate.id)) documents.push(certificate);
  const base = `/cases/${data.id}`;

  return <section className="documents-panel">
    <h4>Archivos cargados en el portal</h4>
    {data.documents === undefined && <ActionForm label="Consultar documentos" run={reload}/>}
    {data.documents?.length === 0 && !certificate && <p>Todavía no hay archivos cargados. Aquí aparecerán la resolución de SENESCYT, los documentos institucionales y la constancia de entrega.</p>}
    {documents.map(document => <div className="info-panel" key={document.id}>
      <strong>{labelFor(document)}</strong>
      <p>{document.file_name || document.id}{document.verification_status && ` · ${document.verification_status}`}</p>
      <div className="admin-inline">
        <ActionForm label={`Descargar ${labelFor(document).toLowerCase()}`} run={() => download(data.id, document.id, document.file_name ?? document.id)}/>
        {document.has_cryptographic_signature === true && <ActionForm label={`Verificar ${labelFor(document).toLowerCase()}`} run={async () => {
          const result = await call<Verification>(`${base}/documents/${document.id}/verify`);
          return [result.verification.status, result.verification.reason].filter(Boolean).join(' · ');
        }}/>}
        {document.has_cryptographic_signature === true && document.verification_status === 'PENDIENTE_REVOCACION' && <ActionForm label={`Re-verificar ${labelFor(document).toLowerCase()}`} run={async () => {
          const result = await call<Verification>(`${base}/documents/${document.id}/reverify`, {});
          await reload();
          return [result.verification.status, result.verification.reason].filter(Boolean).join(' · ');
        }}/>}
      </div>
      {document.has_cryptographic_signature !== true && <p className="field-hint">Sin firma criptográfica registrada.</p>}
    </div>)}
    {data.state === 'EN_LEGALIZACION' && <>
      <ActionForm label="Descargar copia provisional" run={async () => { await downloadProvisional(data.id); return 'Copia provisional descargada.'; }}/>
      <details>
        <summary>Adjuntar documento institucional</summary>
        <ActionForm label="Guardar documento" run={async fields => {
          const pdf = fields.get('document');
          const signature = fields.get('signature');
          if (!(pdf instanceof File) || !pdf.size) throw new Error('Selecciona un PDF.');
          await call(`${base}/documents`, {
            ...await pdfPayload(pdf), kind: fields.get('kind'),
            signature_bundle: await readSignature(signature instanceof File ? signature : null),
          });
          await reload();
          return 'Documento guardado.';
        }}>
          <label>Tipo de documento<select className="form-control" name="kind">
            <option value="certificado">Certificado</option><option value="libro">Libro</option>
            <option value="acta">Acta</option><option value="nomina">Nómina</option>
          </select></label>
          <label>Documento PDF<input className="form-control" name="document" type="file" accept=".pdf,application/pdf" required/></label>
          <details className="admin-entry">
            <summary>Archivo de firma (si está disponible)</summary>
            <label>Archivo generado al firmar<input className="form-control" name="signature" type="file" accept=".json,application/json"/></label>
          </details>
        </ActionForm>
      </details>
    </>}
  </section>;
}
