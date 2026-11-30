# web (Next.js dashboard)

Initialized with the official generator per `stacks.md`:

```bash
cd apps/web
npx create-next-app@latest . --ts --eslint --app --src-dir --use-npm --yes
```

`output: "standalone"` is set in `next.config.ts` so the Dockerfile works.

## Screens to build (see ../../docs/WORKFLOW.md)
- Upload (template / raw / API) + status — `/upload`, `/` (dashboard: templates + uploads)
- Mapping confirm (suggested columns → template fields) — `/uploads/[id]`
- Validation feedback (per-row errors) — `/uploads/[id]`
- Dashboard: findings summary, drill-down to flagged rows, export — `/runs/[id]`

Dashboard charts: follow the `dataviz` guidance when available.

## API access
The browser only calls `/api/...`. The route handler `src/app/api/[...path]/route.ts` proxies
to `${API_URL}/<path>` at request time and injects `X-API-Key: $API_KEY` (both server-side
runtime env, never exposed to the browser). Contract: `../../docs/API.md`.

## Commands
`npm run dev` · `npm run lint` · `npx tsc --noEmit` · `npx vitest run` · `npm run build`
