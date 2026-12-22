---
paths:
  - "**/*.js"
  - "**/*.ts"
  - "**/*.tsx"
  - "**/package.json"
---

* Use explicit `null` checks (`=== null`) instead of truthy checks for APIs that return `null`
* Check Web IDL to determine if an API returns `null` (look for `optional` or nullable types)
* Chrome Extension content scripts: wrap in IIFE `(() => { ... })()` to avoid global scope pollution
* Use function declarations (`export function`, `export default function`) for exported functions, not arrow function expressions (`export const fn = () =>`) - default-exported Preact components and hooks keep `const Name = () => {}` with a trailing `export default Name` instead
* Leave a checked-out submodule (`.gitmodules`) or anything `biome.jsonc`'s `files.includes` subtracts (`node_modules/`, `dist/`, `*.d.ts`, `*.gen.*`) to the conventions its upstream chose - the `paths` above glob them in, so a sweep or an exclusion counted against them reports a different denominator than one that subtracts them first
* Cloudflare Worker entrypoints exporting a handler object literal append `satisfies ExportedHandler<Environment>` (e.g., `export default { email, fetch } satisfies ExportedHandler<Environment>`)
* Answer an HTTP API error with RFC 9457 `application/problem+json` instead of the framework's error helper (h3's `createError`, Hono's `c.text`) - each application keeps its own `problem()` because the value the framework wants back differs (`pages/src/problem.ts` returns through Hono's `Context`, `docker-compose/comfyui/autocomfy/src/server/problem.ts` returns a `Response`), so a shared package would have to be parameterized by framework to serve either
* Node.js HTTP handlers performing expensive downstream calls (external APIs, `fetch` to other services) pass the request's `AbortSignal` into them so client disconnect cancels the work, taking it from `event.req.signal` in h3 and from `getRequest().signal` (`@tanstack/react-start/server`) in TanStack Start server functions, whose server-side handler context carries no `signal` - work detached from the request gets its own `AbortController` instead (`createRunAbortController` / `abortRun` in `docker-compose/comfyui/autocomfy/src/server/run-state.ts`), because srvx aborts the request signal only when the response closes before it finished writing, so after the response is sent nothing can abort it
* Place a `.npmrc` with `ignore-scripts=true` at each Node.js project root; invoke build steps explicitly via `npm run build` (lifecycle scripts from dependencies are disabled for supply-chain safety)
* Call `npm --no-ignore-scripts run <name>` wherever a `pre<name>`/`post<name>` hook has to fire - `ignore-scripts=true` suppresses the package's own lifecycle hooks as well, so a plain `npm run <name>` skips them without any diagnostic, and the flag reopens nothing beyond that invocation because npm exports it to the script as an empty `npm_config_ignore_scripts`, which a nested npm reads as absent and falls back to the `.npmrc` value
* Run a `@jazzer.js/core` target feeding arbitrary input to a function that parses bytes or strings arriving from outside the process (a network peer, a file, a request body) whenever you write or change it, bundling it to JavaScript first, catching in it only the exceptions the function throws by design and keeping each input that failed it as a plain vitest case rather than committing the target or the `crash-*`/`timeout-*` file it writes that input to - input from there can be malformed in ways no hand-written test case anticipates, Jazzer.js resolves a target by appending `.js` to its name, and it reports every exception escaping the target as a crash, so one that lets the function's own rejection through stops at the first malformed input
* Assert in that target, where the code also encodes what it decodes, that re-encoding the decoded value and decoding it again yields the same value, and that decoding the encoding of a value built from the input that the encoder accepts yields that value - a target that only calls the decoder catches crashes but passes a decoder and encoder that disagree, and one that only re-encodes decoded values never hands the encoder a value the decoder does not produce, such as a string whose length the encoder miscounts
* Decide colors, contrast, text size, target size, focus indication, keyboard operability and focus order against the WCAG 2.2 Level AA success criteria (https://www.w3.org/TR/WCAG22/), measuring each contrast ratio against every background the element can actually sit on rather than the one it was tried on, such as a transparent window over arbitrary content or a content script's UI that leaves any color to the host page's cascade - a choice made by eye passes on the screen it was checked on and fails on the others, and nothing in the build reports it
* Build controls from the native HTML element that already carries their role (`<button>`, `<select>`, `<input>`), naming each with an associated `<label>` (`class: "sr-only"` when it should not show) or `aria-label` and marking table headers with `scope` (`cluster/applications/csviewer/components/App.js`), and give a custom widget the role, states and keyboard interaction its pattern in the WAI-ARIA Authoring Practices Guide (https://www.w3.org/WAI/ARIA/apg/patterns/) defines, which shadcn/ui components already implement through Radix UI - a `role` adds no keyboard behavior, so one set without implementing that pattern announces a control that does not respond the way it claims (https://www.w3.org/WAI/ARIA/apg/practices/read-me-first/)
* Give code that coordinates async functions through state they share (deduplicating calls, caching across callers, racing or limiting requests) a vitest test asserting its invariant whenever you write or change it, driving its timers with `vi.useFakeTimers()` and `await vi.runAllTimersAsync()` - fake timers make timers deterministic, and vitest's `testTimeout` already fails a test whose promises all wait on anything but a timer instead of letting it hang

| Export Style | Use |
|--------------|-----|
| `export function name()` | Named exports |
| `export default function Name()` | Default-exported functions (React components) |
| `const Name = () => {}` + `export default Name` | Default-exported Preact components and hooks |
| `export default <class, value, or framework factory call>` | Not governed here - the framework or the value's own shape fixes the form (e.g. `defineConfig({...})`, `SlackFunction(...)`, `defineEventHandler(...)`) |
| `export const` | Non-function values (objects, constants, class instances) |
| `export const` | Builder-pattern APIs that return callable objects (e.g., `createServerFn().handler()`) |
| `export default { ... } satisfies ExportedHandler<Env>` | Cloudflare Worker entrypoints with multiple handlers (`email`, `fetch`, `scheduled`) |

## Reference

If writing tests:
  Read: `.claude/reference/javascript/testing.md`
