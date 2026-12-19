# Portal privado

La aplicación se publica en Vercel y consulta Neon mediante endpoints autenticados. Las investigaciones se inician explícitamente desde Nueva investigación. Historial permite recuperar ejecuciones parciales o interrumpidas tras vencer su reserva de ejecución.

## Acceso

En Vercel, configurar WEB_ACCESS_PASSWORD con una contraseña propia de al menos 16 caracteres y redesplegar. WEB_SESSION_SECRET debe tener al menos 32 caracteres y permanecer como secreto de servidor. Cambiarlo invalida las sesiones existentes. Mantener DATABASE_URL, APIFY_TOKEN, GOOGLE_CREDENTIALS_JSON y SPREADSHEET_ID solo en el backend.

## Asistente

Configurar AI_PROVIDER como openai o anthropic, AI_MODEL con el identificador habilitado para la cuenta y solamente la clave correspondiente, OPENAI_API_KEY o ANTHROPIC_API_KEY. Definir AI_MONTHLY_BUDGET_USD antes de habilitar consultas.

Para modelos distintos de gpt-6.1-terra configurar AI_INPUT_USD_PER_MILLION y AI_OUTPUT_USD_PER_MILLION con las tarifas vigentes. También se pueden sobrescribir ambas tarifas de Terra. No definir claves en el navegador ni en GitHub. Redesplegar después de modificar variables.

La acción Verificar modelo consulta los metadatos del proveedor seleccionado. Cada consulta limita su salida, reserva una cota conservadora y registra tokens y costo estimado con las tarifas configuradas. El costo puede diferir de la factura por descuentos o cambios tarifarios. Una respuesta incierta conserva la cota reservada como gasto estimado. No hay cambio automático de proveedor.

Los registros de consumo de IA utilizan research_runs con kind=ai_usage y cost_usd de Apify igual a cero. El chat carece de herramientas de extracción y escritura comercial. La contabilidad de IA es la única escritura que realiza el módulo.

## Verificación

Ejecutar python -m unittest discover -q. Las pruebas usan fixtures sintéticos. Las pruebas reales y sus costos se registran en STATUS.md. La comparación histórica programada del 26 de diciembre conserva su configuración original.
