# Inventario de ramas de Radar v1

Consulta local del 18-12-2026 después de `git fetch --all --prune`. Los conteos comparan cada rama con `origin/main`.

| Rama remota | Commit | Solo rama | Solo main | Último cambio |
|---|---|---:|---:|---|
| `origin/codex/radar-v1-phase1` | `196ab15` | 4 | 8 | v1: nota de reconciliación en AGENTS (item 11c) |
| `origin/codex/radar-v1-phase2-ddl` | `a4eaf87` | 2 | 7 | v1: documentar recomendaciones de revisión del DDL |
| `origin/codex/radar-v1-phase3a` | `b970aa5` | 5 | 6 | v1: completar pruebas de gate, idempotencia y conciliación |
| `origin/codex/radar-v1-phase3b` | `bcd5daf` | 2 | 5 | v1: enriquecer captura con reseñas atribuibles |
| `origin/codex/radar-v1-phase3c` | `e3779b7` | 2 | 4 | v1: validate remaining sources and capture delta |
| `origin/codex/radar-v1-phase3c-reformulada` | `f757671` | 3 | 4 | v1: expose integrated sample assessment pipeline |
| `origin/codex/radar-v1-phase3d` | `5ff7a1e` | 20 | 3 | v1: note Apify effective D6 charge ceiling |
| `origin/codex/radar-v1-phase3e` | `bf0fbb9` | 7 | 2 | v1: documentar límites y presentación del filtro |
| `origin/codex/radar-v1-phase4` | `f84ee81` | 13 | 2 | v1: verificar pestañas y encabezados de ficha |
| `origin/codex/radar-v1-phase5` | `3640e6b` | 2 | 1 | v1: aclarar consulta y formato de fichas |
| `origin/codex/radar-v1-phase5a` | `3bdab89` | 5 | 0 | Función de estado en Vercel y sincronización de Sheets |
| `origin/feature/senal-clara-oportunidad` | `e84ff56` | 0 | 12 | Fix radar source parsing and run receipts |
| `origin/main` | `88c7f83` | 0 | 0 | Radar v1: guía de uso conversacional (#8) |

## Versión de trabajo

Usar `codex/radar-v1-phase5a` en el repositorio de Pasta al Vuelo. Contiene la sincronización con Sheets, la carga de entorno local y la función de estado de Vercel sobre `main` (88c7f83). La migración 005 está aplicada. La activación de producción se configura localmente en `.env`. La rama `phase5` conserva dos commits de documentación separados. El contenido de COMO_USAR.md coincide en la comparación de árboles con 5A. Las ramas anteriores son referencias históricas; revisar sus diferencias antes de integrar cambios. No fusionar a main sin aprobación.

## Actualizar inventario

```powershell
git fetch --all --prune
git branch -avv
git log --all --graph --oneline --decorate -35
git rev-list --left-right --count origin/main...HEAD
```

Los cambios locales sin seguimiento se conservan al actualizar. Revisar `git status` antes de cambiar de rama.
Consultar siempre `git fetch` y `git status` para confirmar el estado actual. Vercel publica la rama como preview. La rama main requiere aprobación para fusionar.
