from __future__ import annotations

import unicodedata
from typing import Any


def _pdf_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    return ascii_text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def create_provisional_pdf(copy: dict[str, Any]) -> bytes:
    watermark = _pdf_text(copy["watermark"])
    career = _pdf_text(copy["career"])
    case_id = _pdf_text(copy["case_id"])
    issued_at = _pdf_text(copy["issued_at"])
    content = (
        "q\n"
        "0.88 g\n"
        "BT /F1 18 Tf 0.707 0.707 -0.707 0.707 64 360 Tm "
        f"({watermark}) Tj ET\n"
        "Q\n"
        "0 g\n"
        "BT /F1 20 Tf 72 690 Td (Documento provisional) Tj ET\n"
        "BT /F1 12 Tf 72 650 Td (Copia informativa del titulo) Tj ET\n"
        f"BT /F1 14 Tf 72 600 Td ({career}) Tj ET\n"
        f"BT /F1 10 Tf 72 560 Td (Expediente: {case_id}) Tj ET\n"
        f"BT /F1 10 Tf 72 540 Td (Consultada: {issued_at}) Tj ET\n"
        "BT /F1 10 Tf 72 500 Td "
        "(No valida para tramites oficiales ni sustituye la resolucion legalizada.) Tj ET\n"
    ).encode("ascii")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(content)).encode("ascii") + b" >>\nstream\n"
        + content
        + b"endstream",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode("ascii"))
        pdf.extend(body)
        pdf.extend(b"\nendobj\n")

    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        (
            f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(pdf)
