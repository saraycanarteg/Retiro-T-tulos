import { type FormEvent, useState } from 'react';
import { FileCheck2 } from 'lucide-react';
import { type Call, errorMessage, pdfToBase64 } from './api';
import { stateName } from './domain';

type Receipt = {
  document: { id: string; verification_status: string };
  state: string;
  demo: boolean;
  verification?: { reason?: string };
};

const CASE_ID = /^[A-Za-z0-9_-]+$/;

async function readSignature(file: File | null): Promise<object | undefined> {
  if (!file) return undefined;
  if (file.size > 256_000) throw new Error('El paquete de firma supera el límite de 256 kB.');
  const signature: unknown = JSON.parse(await file.text());
  if (!signature || typeof signature !== 'object' || Array.isArray(signature)) {
    throw new Error('El paquete de firma debe contener un objeto JSON.');
  }
  return signature;
}

export function SenescytView({ call }: Readonly<{ call: Call }>) {
  const [caseId, setCaseId] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [confirmation, setConfirmation] = useState<{ id: string; receipt: Receipt } | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const id = caseId.trim();
    const fields = new FormData(form);
    const pdf = fields.get('resolution');
    const signature = fields.get('signature');
    setError('');
    setConfirmation(null);
    if (!CASE_ID.test(id) || id.length > 120) {
      setError('Ingresa un ID válido. Usa letras, números, guiones o guiones bajos.');
      return;
    }
    if (!(pdf instanceof File) || !pdf.size) {
      setError('Adjunta el PDF de la resolución.');
      return;
    }

    setBusy(true);
    try {
      const content = await pdfToBase64(pdf);
      const bundle = await readSignature(signature instanceof File && signature.name ? signature : null);
      const bytes = Uint8Array.from(atob(content), character => character.charCodeAt(0));
      const digest = await crypto.subtle.digest('SHA-256', bytes);
      const expectedHash = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
      const receipt = await call<Receipt>(`/cases/${id}/documents`, {
        kind: 'resolucion',
        content_base64: content,
        file_name: pdf.name,
        media_type: 'application/pdf',
        expected_hash: expectedHash,
        signature_bundle: bundle,
      });
      setConfirmation({ id, receipt });
      form.reset();
      setCaseId('');
    } catch (cause) {
      setError(cause instanceof SyntaxError ? 'El paquete de firma no contiene JSON válido.' : errorMessage(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card summary-card">
      <div className="section-heading">
        <div>
          <h2>Resolución de legalización</h2>
          <p>Ingresa el ID de la petición que te proporcionó la UAR y adjunta la resolución.</p>
        </div>
      </div>
      <form onSubmit={submit}>
        <label className="field-label" htmlFor="resolution-case">ID de la petición</label>
        <input className="form-control" id="resolution-case" required maxLength={120} value={caseId}
          onChange={event => setCaseId(event.target.value)} disabled={busy} autoComplete="off" spellCheck={false}/>
        <p className="field-hint">El expediente debe estar en proceso de legalización.</p>
        <label className="field-label spaced" htmlFor="resolution-file">Resolución en PDF</label>
        <input className="form-control" id="resolution-file" name="resolution" type="file"
          accept=".pdf,application/pdf" aria-describedby="resolution-limit" required disabled={busy}/>
        <p className="field-hint" id="resolution-limit">Tamaño máximo de 3 MB.</p>
        <label className="field-label spaced" htmlFor="resolution-signature">Paquete de firma (JSON)</label>
        <input className="form-control" id="resolution-signature" name="signature" type="file"
          accept=".json,application/json" aria-describedby="resolution-signature-help" disabled={busy}/>
        <p className="field-hint" id="resolution-signature-help">
          Adjunta el paquete de firma verificable. Puedes omitirlo en el entorno de demostración si el servidor lo permite.
        </p>
        {error && <div className="alert error-alert" role="alert">{error}</div>}
        <div className="modal-actions">
          <button className="button button-primary" disabled={busy} type="submit">
            <FileCheck2 size={17}/> {busy ? 'Registrando…' : 'Enviar resolución'}
          </button>
        </div>
      </form>
      {confirmation && (
        <div className="info-panel" role="status">
          <strong>Resolución registrada para {confirmation.id}</strong>
          <p>Documento {confirmation.receipt.document.id} · {stateName(confirmation.receipt.state)}</p>
          <p>Verificación{confirmation.receipt.demo ? ' de demostración' : ''} {confirmation.receipt.document.verification_status}</p>
          {confirmation.receipt.verification?.reason && <p>{confirmation.receipt.verification.reason}</p>}
        </div>
      )}
    </section>
  );
}
