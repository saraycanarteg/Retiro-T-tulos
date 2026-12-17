"""Catálogo sintético compartido por el seed y las nuevas solicitudes demo."""

CAREERS = (
    ("Ingeniería en Sistemas", "director.sistemas", "SIS",
     ("Programación", "Bases de datos", "Redes", "Ingeniería de software")),
    ("Ingeniería Civil", "director.civil", "CIV",
     ("Topografía", "Materiales de construcción", "Estructuras", "Geotecnia")),
    ("Administración de Empresas", "director.administracion", "ADM",
     ("Contabilidad", "Gestión de empresas", "Finanzas", "Planificación estratégica")),
    ("Ingeniería Electrónica", "director.electronica", "ELE",
     ("Circuitos eléctricos", "Electrónica digital", "Control", "Instrumentación")),
    ("Medicina", "director1", "MED",
     ("Anatomía", "Fisiología", "Salud comunitaria", "Práctica clínica")),
)

STUDENT_SCENARIOS = {
    "estudiante1": "cumple",
    "estudiante2": "pendiente",
    "estudiante.cumple": "cumple",
    "estudiante.pendiente": "pendiente",
    "estudiante.sin-datos": "sin-datos",
    "estudiante.documentos": "documentos",
}

DOCUMENTS = (
    ("identidad", "Datos de identificación académica", "Cotejar los datos con el expediente."),
    ("historial", "Historial académico y créditos", "Comprobar que coincide con la malla revisada."),
    ("acta", "Acta de finalización", "Comprobar identificación, fecha y constancia de aprobación."),
)

_COURSES_BY_CAREER = {name: (code, subjects) for name, _, code, subjects in CAREERS}


def demo_evidence(username: str, career: str) -> dict | None:
    scenario = STUDENT_SCENARIOS.get(username)
    program = _COURSES_BY_CAREER.get(career)
    if scenario is None or program is None:
        return None

    code, subjects = program
    pending = scenario == "pendiente"
    curriculum = {
        "version": f"{code}-DEMO-01",
        "courses": [
            {
                "code": f"{code}-{index:02}",
                "name": name,
                "credits": 4,
                "approved": not pending or index != len(subjects),
            }
            for index, name in enumerate(subjects, 1)
        ],
        "requirements": [
            {"name": "Prácticas supervisadas", "fulfilled": not pending},
            {"name": "Trabajo de titulación", "fulfilled": True},
        ],
    }
    documents = []
    for document, label, instruction in DOCUMENTS:
        status = "disponible"
        if scenario == "sin-datos":
            status = "sin_datos"
        elif scenario == "documentos" and document == "acta":
            status = "pendiente"
        documents.append({"id": document, "label": label, "instruction": instruction, "status": status})
    return {
        "source": "Datos sintéticos de demostración",
        "curriculum": None if scenario == "sin-datos" else curriculum,
        "documents": documents,
    }
