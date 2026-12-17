"""Reglas de decisión para expedientes con evidencia de revisión registrada."""

from fastapi import HTTPException


def academic_status(curriculum: dict | None) -> str:
    if not curriculum:
        return "sin_datos"
    all_courses = all(course["approved"] for course in curriculum["courses"])
    all_requirements = all(item["fulfilled"] for item in curriculum["requirements"])
    return "cumple" if all_courses and all_requirements else "pendiente"


def validate_approval(evidence: dict, stage: str, checked_documents: list[str]) -> None:
    if stage == "curricular":
        status = academic_status(evidence.get("curriculum"))
        if status == "sin_datos":
            raise HTTPException(422, "No se puede aprobar sin evidencia de la malla curricular.")
        if status == "pendiente":
            raise HTTPException(422, "No se puede aprobar mientras existan requisitos curriculares pendientes.")
        return

    documents = evidence["documents"]
    if not documents or any(item["status"] != "disponible" for item in documents):
        raise HTTPException(422, "Faltan documentos para completar la revisión UAR.")
    required = {item["id"] for item in documents}
    if set(checked_documents) != required:
        raise HTTPException(422, "Confirma el cotejo de todos los documentos de la lista.")
