# VM Windows y Network Notepad

**Estado:** inventario de host completado; VM Windows y Network Notepad todavía no disponibles.
**Referencia de planificación provisional:** `Documentos/planv2.0.0.md`, rama remota `docs/plan-v2-alineacion-normativa`.
**No se instaló ni creó software/VM en esta etapa.**

## 1. Resultado del inventario

| Elemento | Observación comprobada | Consecuencia |
|---|---|---|
| Sistema físico | Windows 11 Pro, PowerSpec G167 | El equipo consultado es el host físico, no una VM Windows. |
| CPU | AMD Ryzen 5 5600G, 6 núcleos/12 lógicos | Suficiente para una VM de 4 vCPU si la virtualización anidada no bloquea Docker. |
| Memoria | 15.9 GB total; 2.4 GB disponibles durante la consulta | No arrancar una VM de 8 GB mientras el host solo tiene 2.4 GB libres; cerrar cargas y volver a medir. |
| Disco C: | 463.3 GB total, 27.8 GB libres | Evitar guardar el disco virtual en C:. |
| Disco D: | 953.9 GB total, 531.8 GB libres | Ubicación recomendada para el disco virtual y evidencias del laboratorio. |
| VMware Workstation | Ejecutables presentes bajo `C:\Program Files (x86)\VMware\VMware Workstation` | Hay hipervisor disponible para crear la VM cuando se cuente con ISO/licencia y recursos libres. |
| VMs encontradas | `Ubuntu-Server-Lab`, Ubuntu 64-bit, 2 vCPU, 4096 MB, NAT; actualmente apagada. `vmrun list` reportó 0 VMs en ejecución. | No es una VM Windows; no satisface el requisito de abrir Network Notepad. |
| Hyper-V | `Get-VM` no disponible; consulta de característica Windows requiere elevación | No se habilitó ni cambió Hyper-V. VMware es el hipervisor detectado. |
| Network Notepad | No aparece en rutas estándar, registro de desinstalación ni procesos revisados | No es posible probar guardar/exportar dentro de la aplicación desde este estado. |

El parámetro `HypervisorPresent=True` en Windows no prueba que exista un invitado Windows. La VM Ubuntu fue identificada leyendo su `.vmx`; no se modificó.

## 2. VM recomendada para la actividad

El plan v2 exige una VM Windows para Network Notepad y el PR propone Docker Compose. Antes de alojar también el stack en el invitado hay que validar virtualización anidada. Configuración de laboratorio sugerida, no existente:

- VMware Workstation con Windows 11 x64; usar ISO/licencia que el equipo tenga autorización para emplear.
- 4 vCPU.
- 8 GB RAM para interfaz gráfica, Docker Desktop/WSL2 y el stack de cinco servicios; con el host observado, liberar RAM y medir de nuevo antes de asignarlos. Si solo se usa Network Notepad, se puede evaluar 4 GB, pero no se presume que el Compose vaya a ejecutarse dentro de ese invitado.
- Disco virtual dinámico de 80 GB en D:.
- UEFI/Secure Boot y TPM virtual conforme al asistente de VMware para Windows 11.
- Red NAT o host-only para laboratorio; no bridge a la LAN de ESPE/Internet institucional. No se ha asignado IP.
- Snapshot limpio después de Windows/Tools y antes de instalar Docker/Network Notepad.

**Bloqueos:** no localicé una ISO Windows 11 en `Downloads`, Hyper-V no está disponible por comandos de esta sesión, la memoria libre actual es baja y la virtualización anidada aún no se ha probado. Por eso no se creó la VM ni se habilitó una característica del sistema.

### Crear la VM manualmente en VMware Workstation

1. Descarga una ISO Windows 11 x64 desde Microsoft y verifica que el equipo dispone de licencia/activación válida. No uses ISOs de terceros.
2. Abre VMware Workstation → **File → New Virtual Machine → Custom**.
3. Selecciona la ISO. Configura **Windows 11 x64**, firmware **UEFI**, Secure Boot y TPM virtual con las opciones que ofrezca tu versión de VMware.
4. Guarda la VM en una carpeta nueva bajo `D:\Virtual Machines\ESPE-Windows-Lab`.
5. Asigna 4 procesadores virtuales y 8 GB de RAM para probar Compose; si el host no mantiene recursos suficientes, reduce el alcance a Network Notepad en el invitado y ejecuta Compose fuera del invitado solo después de acordar ese diseño.
6. Crea un disco virtual dinámico de 80 GB en D:.
7. Configura la red como **NAT** o **Host-only**. No elijas Bridge para esta demo.
8. Instala Windows, VMware Tools y actualizaciones. En VMware, abre las propiedades de CPU y activa la opción de virtualización anidada solo si Docker Desktop/WSL2 se ejecutará dentro del invitado; después valida que Docker arranca. No se ha probado en este host.
9. Comprueba recursos del host después de iniciar sesión. Si se acerca a memoria comprometida/espacio bajo, apaga la VM antes de instalar el stack.

### Comandos de comprobación de solo lectura

PowerShell del host:

```powershell
# Host y recursos
Get-CimInstance Win32_ComputerSystem |
  Select-Object Manufacturer, Model, HypervisorPresent,
    @{N='RAM_GB';E={[math]::Round($_.TotalPhysicalMemory/1GB,1)}}
Get-CimInstance Win32_OperatingSystem |
  Select-Object @{N='RAM_disponible_GB';E={[math]::Round($_.FreePhysicalMemory/1MB,1)}}
Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" |
  Select-Object DeviceID, @{N='Libre_GB';E={[math]::Round($_.FreeSpace/1GB,1)}}

# VMs iniciadas en VMware
& 'C:\Program Files (x86)\VMware\VMware Workstation\vmrun.exe' list

# Inventario de archivos de VM en la ubicación de usuario
Get-ChildItem "$env:USERPROFILE\Documents\Virtual Machines" -Filter '*.vmx' -File -Recurse
```

`vmrun list` solo enumera VM activas, así que complementa el resultado con `.vmx` en las carpetas de inventario que use el equipo.

## 3. Instalar/verificar Network Notepad

No está instalado en el host revisado ni en la VM Ubuntu. Network Notepad es necesario porque el plan v2 requiere un diagrama de red editable en esa aplicación. La página oficial publica **Freeware Edition 6.1.9** para Windows 11/10/8 y .NET Framework 4.x ([descarga oficial](https://www.networknotepad.com/download.shtml)). La instalación debe realizarse en la VM Windows una vez disponible. Si se instala en un usuario no administrador, la página indica que puede requerir credenciales de administrador y recomienda el alcance por defecto “Everyone who uses this computer”.

Pasos dentro del invitado Windows:

1. Abre la página oficial de descargas y selecciona Freeware Edition 6.1.9 para Windows 11.
2. Ejecuta el instalador descargado desde el proveedor oficial. Si aparece una solicitud de credenciales administrativas, el propietario de la VM debe autorizarlas; no las compartas en el chat.
3. Abre Network Notepad y comprueba **Help → About**: debe mostrar 6.1.9.
4. En un documento nuevo, coloca dos objetos, agrega una etiqueta y conéctalos desde el modo Link.
5. Guarda como `red-espe-lab.ndg` en la carpeta de entregables.
6. Cierra el documento, vuelve a abrir el `.ndg` y comprueba que objetos y conexión permanecen.
7. En el menú circular selecciona **File → Export To Bitmap Graphics File**, elige PNG, y guarda `red-espe-lab.png`.
8. Abre el PNG y verifica que texto y flechas no estén cortados. El manual oficial describe el guardado/apertura y exportación PNG en su [ayuda de Network Notepad](https://www.networknotepad.com/Help/Client.html).

En la revisión actual estos pasos no se ejecutaron porque no hay invitado Windows ni Network Notepad. Las fuentes vectoriales/de texto adjuntas sirven como diseño previo; todavía no son un `.ndg` producido por Network Notepad.
