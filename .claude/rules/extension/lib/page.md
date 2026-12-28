---
paths:
  - "extension/lib/page.js"
  - "extension/tests/compatibility/playwright.spec.ts"
---

* Give every class in `extension/lib/page.js` Playwright's method names, option names, defaults, return values and kinds of failure, and settle any open question about them (return type, option semantics, how options combine) by reading playwright-core's own implementation for that method rather than designing an API - the templates under `extension/automation/` are written as Playwright scripts, so a behavior that differs fails only at run time inside a template that reads as correct
* Substitute the nearest extension-available counterpart where Playwright returns or writes something only Node.js has - `Uint8Array` for `Buffer`, and a file under the Downloads directory, checked with `checkDownloadPath`, for a `path` on the local filesystem
* Reject an option or method that is not implemented through `checkOptions` or a `... is not implemented` error instead of ignoring it - an ignored option lets a template run with behavior other than the one it asked for and report success
* Add a case to `CASES` in `extension/tests/compatibility/playwright.spec.ts` for each method, option or failure added to `extension/lib/page.js`, comparing what a template would observe rather than raw bytes - the spec runs every case against real Playwright and against `page.js` on the same browser, and is the only place a divergence shows up before a template hits it
