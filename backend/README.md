# Backend de Alexander

Prototipo local FastAPI. Ejecutar desde la carpeta backend con Python 3.12.

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

Abrir http://127.0.0.1:8000/docs para consultar OpenAPI. En las operaciones protegidas indicar X-Demo-User y X-Demo-Role. Roles de prueba: estudiante, director, uar, senescyt.

## Alcance y límites

La API usa memoria y reinicia sus datos al detenerse. Las cabeceras permiten suplantar roles y sirven exclusivamente para demostración local. No exponer esta aplicación a Internet. El depósito acepta contenido ficticio de texto y conserva solo metadatos y hash, no archivos reales. No implementa firmas digitales, revocación, autenticación real, PostgreSQL, almacenamiento de objetos ni notificaciones externas. La confirmación y entrega son simuladas.

## Integración

Carlos puede reemplazar Store por persistencia transaccional y autorización real. Stiven debe sustituir demo_verify por verificación de firma, cadena y revocación confiables antes de permitir confirmación real. Saray puede consumir el contrato en /openapi.json. Lazo puede automatizar los recorridos de integración y mantener el diagrama en Network Notepad. Las reglas de carrera, feriados, protección de datos y controles de producción siguen pendientes de integración.

