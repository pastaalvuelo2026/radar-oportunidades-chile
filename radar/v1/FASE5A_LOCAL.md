# Radar v1 — entorno local y sincronización

Desde la raíz del repositorio, en PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r radar/v1/requirements.txt
.\.venv\Scripts\python.exe -m radar.v1.entorno setup
```

El asistente solicita la URL de Neon y el token de Apify con entrada oculta, y la ruta al JSON de Google. Usa la cadena de conexión de la rama main de `mute-pine-08167549` y el JSON descargado de la cuenta de servicio `radar-sheets-writer@importalofacil.iam.gserviceaccount.com`. Guarda los valores en `.env` en la raíz, excluido de Git. Conserva el JSON de Google fuera del repositorio. El archivo local contiene secretos en texto plano y debe quedar bajo una cuenta de Windows protegida.

El comando `entorno run` carga `.env` para el proceso Python. Las variables ya presentes en el proceso tienen prioridad. Se admite la configuración anterior en `.secrets/radar.json` si no existe `.env`. No compartas estos archivos ni sus valores.

Para copiar una configuración anterior a `.env` sin sobrescribir archivos existentes, usa `python -m radar.v1.entorno migrate` desde la raíz.

```powershell
.\.venv\Scripts\python.exe -m radar.v1.entorno check
```

La comprobación consulta Neon en una transacción de solo lectura, consulta el perfil de Apify sin ejecutar actores y lee una celda de Sheets con la cuenta de servicio. La conexión de Neon se contrasta con el endpoint de main conocido al preparar este entorno. Si cambia el endpoint, verificarlo en Neon antes de actualizar `NEON_HOST`.

Para cargar las variables en un proceso Python sin imprimirlas

```powershell
.\.venv\Scripts\python.exe -m radar.v1.entorno run -m unittest discover -s radar/v1/tests
```

## Sincronización

La migración 005 fue aprobada y aplicada en Neon main. Añade una cola con destino y payload JSON de presentación. El código permanece desactivado por defecto. Se puede habilitar con `RADAR_V1_SHEET_SYNC=1` en el proceso. Para una prueba, configurar `RADAR_V1_SHEET_ID` y `RADAR_V1_STAGING_SHEET_ID` con el mismo ID de staging elegido por el propietario. Las pestañas y encabezados deben existir previamente. La hoja del piloto queda bloqueada. La producción requiere autorización explícita y la variable adicional `RADAR_V1_ALLOW_PRODUCTION_WRITE=YES`.

El orquestador encola la presentación después de persistir el snapshot y calcular la decisión. Publica Conceptos, Publicaciones y Mis barridas. Conserva las columnas manuales de Conceptos. Las pestañas de detalle y presupuesto siguen pendientes de integración automática. Una caída entre la persistencia del snapshot y el encolado puede requerir reconstrucción manual. Los errores de encolado se devuelven en `sheet_sync` para revisión.

Con la misma configuración de destino, `SheetSync(repo, GoogleSheetsWriter()).retry_pending()` reintenta trabajos pendientes sin ejecutar actores. Hay hasta cinco intentos por trabajo y hasta tres intentos HTTP para errores transitorios de escritura. Los trabajos agotados quedan pendientes para revisión. No se ejecuta un proceso en segundo plano.


## Rutas verificadas

- GitHub https://github.com/pastaalvuelo2026/radar-oportunidades-chile
- Vercel https://vercel.com/vuelo/radar-oportunidades-chile/settings/git
- Neon proyecto `mute-pine-08167549`, rama `main` (`br-raspy-field-av6a77yw`), base `neondb`, esquema `radar_v1`.
- Sheets https://docs.google.com/spreadsheets/d/18TfNanxf77xFSZjkZAVdZpy3WhEU76gmxPw_0no8_JE/edit
- Apify https://console.apify.com/account/integrations y MCP de Codex.

La lectura local de Neon y Sheets respondió correctamente. El token local
de Apify se verificó correctamente. La identidad del MCP se
verificó por separado. Vercel registró el commit 94c21a8 como BLOCKED con
un enlace de diagnóstico de colaboración. Revisar la identidad del autor
del commit antes de depender del despliegue.

Desde PowerShell, en la raíz del repositorio

```powershell
git fetch --all --prune
git status --short --branch
git switch codex/radar-v1-phase5a
git pull --ff-only
.\.venv\Scripts\python.exe -m radar.v1.entorno check
```

Si hay cambios locales, revisarlos antes de cambiar de rama. Consultar
`INVENTARIO_RAMAS.md` para comparar las versiones disponibles.

La hoja de prueba es https://docs.google.com/spreadsheets/d/1Xq3SZ1loRo7g0stim1ujSNlvmm4mlxVGPRMxxEuHiPI/edit. Se comprobó una publicación de prueba mediante la cola y su lectura posterior. Las pruebas completas del flujo siguen pendientes.
