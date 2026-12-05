# IA Relay — relevo de IAs en este repositorio

Este repositorio usa **IA Relay**: varias IAs de OpenCode se turnan por etapas para analizar, implementar y revisar issues. GitHub es la fuente de verdad: los issues son la cola de trabajo, los labels el estado, los PRs la entrega.

## Etapas y labels

| Etapa | Label | Quien actua | Resultado |
|---|---|---|---|
| Planificar | `ai:plan` | Planner | Comentario con el plan + label `ai:planned` |
| Implementar | `ai:code` | Coder | Rama `ai/issue-<n>` + PR + label `ai:review` |
| Revisar | `ai:review` | Reviewer | Veredicto en el PR; `ai:done` si aprueba o `ai:code` si pide cambios |
| Cerrado | `ai:done` | Humano | Merge del PR |
| Atascado | `ai:blocked` | Humano | Requiere decision |

Tambien puedes comentar `/ai plan`, `/ai code`, `/ai review` o `/ai next` en cualquier issue/PR.

## Uso rapido

1. Abre un issue describiendo la tarea (usa la plantilla "Tarea para IA Relay").
2. Anade el label `ai:plan`.
3. Sigue el progreso en el issue. Cuando veas `ai:planned`, cambia a `ai:code` (o comenta `/ai next`).
4. Cuando el PR este aprobado (`ai:done`), haz merge.

## Configuracion

### Secretos (Settings → Secrets and variables → Actions → Secrets)

- `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GOOGLE_API_KEY`: al menos la clave del proveedor de cada modelo configurado.

### Variables (Settings → Secrets and variables → Actions → Variables)

| Variable | Default | Descripcion |
|---|---|---|
| `AI_PLAN_MODEL` | `google/gemini-2.5-pro` | Modelo Planner |
| `AI_CODE_MODEL` | `anthropic/claude-sonnet-4-5` | Modelo Coder |
| `AI_REVIEW_MODEL` | `openai/gpt-5` | Modelo Reviewer |

Los IDs de modelo deben ser validos para OpenCode (`opencode models`). Puedes cambiarlos sin tocar el workflow.

## Reglas de seguridad

- Las IAs nunca hacen push directo a `main`; siempre via PR.
- Las claves API solo viven en GitHub Secrets, nunca en el codigo ni en issues.
- La revision humana final antes del merge es responsabilidad de @natopacheco28-oss.

## Costes

Cada etapa ejecuta un workflow de GitHub Actions y llamadas a la API del proveedor configurado. Revisa el consumo de tus claves API si usas muchos issues a la vez.
