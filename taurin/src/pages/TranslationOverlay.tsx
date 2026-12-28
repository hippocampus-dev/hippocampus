import { listen, type UnlistenFn } from "@tauri-apps/api/event";
import { getCurrentWindow, LogicalSize } from "@tauri-apps/api/window";
import { h } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";
import { growUpward } from "../growUpward.ts";
import useOverlayDrag from "../hooks/useOverlayDrag.ts";
import usePressOrDrag from "../hooks/usePressOrDrag.ts";
import type { RealtimeTranslationDelta } from "../ipc/types/realtime_translation.gen";
import { splitSentences } from "../sentences.ts";

const MAX_TRANSLATION_SENTENCES = 3;
const RESIZE_DELAY = 100;
// height of translation-overlay in tauri.conf.json
const MIN_HEIGHT = 240;

const TranslationOverlay = ({}) => {
  const [translation, setTranslation] = useState<string[]>([]);

  const ref = useRef<HTMLDivElement | null>(null);
  const shift = useRef(0);

  const startDragging = useOverlayDrag(shift);

  const dragHandlers = usePressOrDrag(
    () => {},
    () => {
      shift.current = Math.round(
        (window.innerHeight - MIN_HEIGHT) * window.devicePixelRatio,
      );
      startDragging();
    },
  );

  useEffect(() => {
    let timer = 0;
    const removeEventListeners: UnlistenFn[] = [];

    // outerPosition() stays at the previous position until the move settles (tao src/platform_impl/linux/window.rs)
    const scheduleResize = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(async () => {
        const height = Math.max(MIN_HEIGHT, ref.current?.offsetHeight ?? 0);
        await growUpward(shift, height - MIN_HEIGHT);
        if (height !== window.innerHeight) {
          // Equal limits keep the undecorated window's edges from being dragged
          await getCurrentWindow().setSizeConstraints({
            minWidth: window.innerWidth,
            maxWidth: window.innerWidth,
            minHeight: height,
            maxHeight: height,
          });
          await getCurrentWindow().setSize(
            new LogicalSize(window.innerWidth, height),
          );
        }
      }, RESIZE_DELAY);
    };

    const observer = new ResizeObserver(scheduleResize);
    observer.observe(ref.current!);

    (async () => {
      // show and place in src-tauri/src/commands/overlay.rs move the window's top to the saved position
      removeEventListeners.push(
        await getCurrentWindow().listen("overlay-placed", () => {
          shift.current = 0;
          scheduleResize();
        }),
      );
      removeEventListeners.push(
        await getCurrentWindow().onMoved(scheduleResize),
      );
    })();

    return () => {
      window.clearTimeout(timer);
      observer.disconnect();
      for (const removeEventListener of removeEventListeners) {
        removeEventListener();
      }
    };
  }, []);

  useEffect(() => {
    const removeEventListeners: UnlistenFn[] = [];

    (async () => {
      removeEventListeners.push(
        await listen("realtime-translation-started", () => {
          setTranslation([]);
        }),
      );
      removeEventListeners.push(
        await listen<string>("realtime-translation-font-size", (event) => {
          document.documentElement.style.fontSize = `${event.payload}px`;
        }),
      );
      removeEventListeners.push(
        await listen<RealtimeTranslationDelta>(
          "realtime-translation-delta",
          (event) => {
            const { kind, delta } = event.payload;
            if (kind === "Source") return;
            setTranslation((sentences) =>
              splitSentences(sentences.join("") + delta).slice(
                -MAX_TRANSLATION_SENTENCES,
              ),
            );
          },
        ),
      );
    })();

    return () => {
      removeEventListeners.forEach((removeEventListener) =>
        removeEventListener(),
      );
    };
  }, []);

  return h(
    "div",
    {
      class:
        "flex flex-col justify-end w-screen h-screen m-0 overflow-hidden cursor-move",
      ...dragHandlers,
    },
    h(
      "div",
      { ref: ref, class: "shrink-0 px-4 py-3" },
      translation.length === 0
        ? h(
            "p",
            { class: "text-gray-200 text-sm" },
            h("span", { class: "bg-black/60 px-1" }, "Listening..."),
          )
        : h(
            "p",
            { class: "break-words text-white text-lg font-semibold" },
            h(
              "span",
              { class: "bg-black/60 px-1 box-decoration-clone" },
              translation.join("").trim(),
            ),
          ),
    ),
  );
};

export default TranslationOverlay;
