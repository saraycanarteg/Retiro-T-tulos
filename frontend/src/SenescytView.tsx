import { type FormEvent, useRef, useState } from 'react';
import { FileCheck2 } from 'lucide-react';
import { ApiError, type Call, errorMessage, pdfPayload, readSignature } from './api';
import { stateName } from './domain';

type Receipt = {
  document: { id: string; verification_status: string };
  state: string;
  demo: boolean;
  verification?: { reason?: string };
};

const CASE_ID = /^[A-Za-z0-9_-]+$/;
// PENDIENTE_REVOCACION y otros estados nuevos se muestran con un nombre legible.
const signatureNames: Record<string, string> = {
  VALIDA: 'válida',
  FALLIDA: 'no válida',
  INVALIDA: 'no válida',
  PENDIENTE: 'pendiente de verificación',
  PENDIENTE_REVOCACION: 'pendiente de comprobar la revocación',
  REVOCADO: 'revocada',
  EXPIRADO: 'expirada',
};

/** Un ID equivocado es el error más común: se explica qué hacer en lugar del mensaje técnico. */
function resolutionError(cause: unknown) {
  if (cause instanceof ApiError) {
    if (cause.status === 404) return 'No existe una petición con ese ID. Revisa que esté completo o confírmalo con la UAR.';
    if (cause.status === 409) {
      if (/estado no habilitado/i.test(cause.message)) return 'Esa petición no está esperando una resolución de SENESCYT: puede que ya tenga una registrada o que siga en revisión. Confirma el ID con la UAR.';
      return 'No se pudo registrar la resolución en el estado actual. Confirma con la UAR que la petición esté en legalización.';
    }
    if (cause.status === 403) return 'Tu sesión no tiene permiso para registrar esta resolución. Inicia sesión nuevamente o consulta a la UAR.';
  }
  return errorMessage(cause);
}

export function SenescytView({ call }: Readonly<{ call: Call }>) {
  const [caseId, setCaseId] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [confirmation, setConfirmation] = useState<{ id: string; receipt: Receipt } | null>(null);
  const [showSignature, setShowSignature] = useState(false);
  const [needsSignature, setNeedsSignature] = useState(false);
  const pdfInput = useRef<HTMLInputElement>(null);
  const signatureInput = useRef<HTMLInputElement>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const id = caseId.trim();
    const pdf = pdfInput.current?.files?.[0];
    const signature = signatureInput.current?.files?.[0] ?? null;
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
      const receipt = await call<Receipt>(`/cases/${id}/documents`, {
        ...await pdfPayload(pdf),
        kind: 'resolucion',
        signature_bundle: await readSignature(signature),
      });
      setConfirmation({ id, receipt });
      form.reset();
      setCaseId('');
      setShowSignature(needsSignature);
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 422 && /requiere firma criptográfica/i.test(cause.message)) {
        setShowSignature(true);
        setNeedsSignature(true);
        setError('El servidor exige el archivo de firma. Adjunta el que generó el sistema de firma junto con el PDF.');
      } else {
        setError(resolutionError(cause));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card summary-card">
      <div className="section-heading">
        <div>
          <h2>Resolución de legalización</h2>
          <p>Copia el identificador que te entregó la UAR, adjunta la resolución y revisa el comprobante al enviarla.</p>
        </div>
      </div>
      <form onSubmit={submit}>
        <label className="field-label" htmlFor="resolution-case">ID de la petición</label>
        <input className="form-control" id="resolution-case" required maxLength={120} value={caseId}
          onChange={event => setCaseId(event.target.value)} disabled={busy} autoComplete="off" spellCheck={false}/>
        <p className="field-hint">El expediente debe estar en proceso de legalización.</p>
        <label className="field-label spaced" htmlFor="resolution-file">Resolución en PDF</label>
        <input className="form-control" id="resolution-file" name="resolution" type="file" ref={pdfInput}
          accept=".pdf,application/pdf" aria-describedby="resolution-limit" required disabled={busy}/>
        <p className="field-hint" id="resolution-limit">Tamaño máximo de 3 MB.</p>
        <details className="admin-entry signature-options" data-tour="resolution-signature"
          open={showSignature} onToggle={event => setShowSignature(event.currentTarget.open)}>
          <summary>Archivo de firma {needsSignature ? '(obligatorio)' : '(si se requiere)'}</summary>
          <label className="field-label spaced" htmlFor="resolution-signature">Archivo generado al firmar</label>
          <input className="form-control" id="resolution-signature" name="signature" type="file" ref={signatureInput}
            accept=".json,application/json" aria-describedby="resolution-signature-help" required={needsSignature}
            disabled={busy} onInvalid={() => setShowSignature(true)}/>
          <p className="field-hint" id="resolution-signature-help">
            Selecciona el archivo adicional que te entregó el sistema de firma, en formato .json.
          </p>
        </details>
        {error && <div className="alert error-alert" role="alert">{error}</div>}
        <div className="modal-actions">
          <button className="button button-primary" data-tour="resolution-submit" disabled={busy} type="submit">
            <FileCheck2 size={17}/> {busy ? 'Registrando…' : 'Enviar resolución'}
          </button>
        </div>
      </form>
      {confirmation && (
        <div className="info-panel" data-tour="resolution-receipt" role="status">
          <strong>Resolución registrada para {confirmation.id}</strong>
          <p>Estado de la petición: {stateName(confirmation.receipt.state)}</p>
          <p>Firma: {signatureNames[confirmation.receipt.document.verification_status] ?? confirmation.receipt.document.verification_status}{confirmation.receipt.demo ? ' (verificación de demostración)' : ''}</p>
          {confirmation.receipt.verification?.reason && <p>{confirmation.receipt.verification.reason}</p>}
          {confirmation.receipt.state === 'PENDIENTE_CONFIRMACION_DEMO' && <p>La UAR confirmará cuándo el título está listo para retiro.</p>}
        </div>
      )}
    </section>
  );
}
