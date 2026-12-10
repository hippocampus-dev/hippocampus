---
paths:
  - "moonlander/keymap.c"
  - "moonlander/config.h"
  - "moonlander/rules.mk"
  - "moonlander/moonlander.bin"
---

* Change `moonlander/keymap.c`, `moonlander/config.h`, `moonlander/rules.mk` and `moonlander/moonlander.bin` together - the `.bin` is the build of the other three and the only file that gets flashed, and nothing in this repository rebuilds it, so a source edit left unbuilt never reaches the keyboard and a `.bin` replaced alone leaves the sources describing another layout (the firmware reports `SERIAL_NUMBER` from `config.h` as its USB serial, naming the Oryx layout and revision it was built from)
* Build the `.bin` on the `firmware{N}` branch of `https://github.com/zsa/qmk_firmware` whose `N` is the major `qmkVersion` Oryx records for the revision `SERIAL_NUMBER` names as `{hashId}/{revisionId}` (`revision { qmkVersion }` of `layout(hashId, geometry: "moonlander", revisionId)` on `https://oryx.zsa.io/graphql`) - a `24.0` export on `firmware25` fails in `keyboards/zsa/moonlander/moonlander.c` with `LED_LEVEL` undeclared
