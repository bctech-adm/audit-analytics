# web (Next.js dashboard)

Not initialized yet (offline scaffold). Initialize with the official generator per `stacks.md`:

```bash
cd apps/web
npx create-next-app@latest . --ts --eslint --app --src-dir --use-npm
```

Then set `output: "standalone"` in `next.config.ts` so the Dockerfile works.

## Screens to build (see ../../docs/WORKFLOW.md)
- Upload (template / raw / API) + status
- Mapping confirm (suggested columns → template fields)
- Validation feedback (per-row errors)
- Dashboard: findings summary, drill-down to flagged rows, export

Dashboard charts: follow the `dataviz` guidance when available. Talk to the API at `NEXT_PUBLIC_API_URL`.
