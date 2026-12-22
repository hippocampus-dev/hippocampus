---
name: frontend
description: Frontend coding conventions using Preact and Tailwind. Use when writing or reviewing frontend JavaScript, HTML, or CSS code for web UI components.
keywords: preact, tailwind, frontend, フロントエンド, UI, コンポーネント, css, html
---

* Use Preact unless otherwise specified
* Use Tailwind unless otherwise specified

## Framework Selection

| Framework | When to Use |
|-----------|-------------|
| Next.js + shadcn/ui | `workers/` directory (Cloudflare Workers) |
| Preact + Tailwind | `cluster/applications/` static frontends |
| TanStack Start + shadcn/ui | `docker-compose/` service web UIs |

## Preact

* Create elements with `h` function instead of JSX/TSX syntax

## TanStack Start

* Put a module that reads `process.env`, imports `node:*`, or holds module-global mutable state under `src/server/`
* Keep `src/lib/` for modules both the browser and the server import, such as shared type declarations and the shadcn `cn` helper
