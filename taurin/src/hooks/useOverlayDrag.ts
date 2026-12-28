import { invoke } from "@tauri-apps/api/core";
import type { UnlistenFn } from "@tauri-apps/api/event";
import { getCurrentWindow } from "@tauri-apps/api/window";
import type { RefObject } from "preact";
import { useEffect, useRef } from "preact/hooks";

const POSITION_SAVE_DELAY = 500;

// shift is how many physical pixels an overlay grown upward currently sits above its saved position
const useOverlayDrag = (shift?: RefObject<number>) => {
  const drag = useRef<"idle" | "moving" | "settled">("idle");

  useEffect(() => {
    let timer = 0;
    let saved: string | null = null;
    const removeEventListeners: UnlistenFn[] = [];

    const handleMouseMove = (event: MouseEvent) => {
      // GTK delivers a mousemove without buttons while startDragging hands the pointer over, before the first move
      if (drag.current === "settled" && (event.buttons & 1) === 0) {
        drag.current = "idle";
      }
    };
    window.addEventListener("mousemove", handleMouseMove);

    (async () => {
      // show and place in src-tauri/src/commands/overlay.rs move the window without a drag
      removeEventListeners.push(
        await getCurrentWindow().listen("overlay-placed", () => {
          drag.current = "idle";
          window.clearTimeout(timer);
        }),
      );
      // startDragging hands the drag to the window manager, so a settled run of moves is what marks its end
      removeEventListeners.push(
        await getCurrentWindow().onMoved(({ payload }) => {
          const position = {
            x: payload.x,
            y: payload.y + (shift?.current ?? 0),
          };
          const moved = `${position.x},${position.y}`;
          // GTK reports a move for every configure event, resizes included, and the first one is the position the overlay was shown at
          if (saved === null || saved === moved) {
            saved = moved;
            return;
          }
          saved = moved;
          if (drag.current === "idle") return;

          window.clearTimeout(timer);
          drag.current = "moving";
          timer = window.setTimeout(async () => {
            drag.current = "settled";
            await invoke("save_overlay_position", { position });
          }, POSITION_SAVE_DELAY);
        }),
      );
    })();

    return () => {
      window.removeEventListener("mousemove", handleMouseMove);
      window.clearTimeout(timer);
      for (const removeEventListener of removeEventListeners) {
        removeEventListener();
      }
    };
  }, []);

  return () => {
    drag.current = "moving";
    getCurrentWindow().startDragging();
  };
};

export default useOverlayDrag;
