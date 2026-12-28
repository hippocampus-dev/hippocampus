---
paths:
  - "**/*.css"
---

* Decide colors, contrast, text size, target size and focus indication against the WCAG 2.2 Level AA success criteria (https://www.w3.org/TR/WCAG22/), measuring each contrast ratio against every background the element can actually sit on rather than the one it was tried on, such as a transparent window over arbitrary content or a content script's UI that leaves any color to the host page's cascade - a choice made by eye passes on the screen it was checked on and fails on the others, and nothing in the build reports it
* Leave a checked-out submodule (`.gitmodules`) or anything under `node_modules/` to the conventions its upstream chose - the `paths` above glob them in, so a sweep that forgets to subtract them reports a different denominator than one that does
