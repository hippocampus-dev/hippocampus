import { listen, type UnlistenFn } from "@tauri-apps/api/event";
import { h } from "preact";
import { useEffect, useState } from "preact/hooks";
import useOverlayDrag from "../hooks/useOverlayDrag.ts";
import type { RealtimeTranslationDelta } from "../ipc/types/realtime_translation.gen";
import { splitSentences } from "../sentences.ts";

const MAX_TRANSLATION_SENTENCES = 3;

const TranslationOverlay = ({}) => {
  const [translation, setTranslation] = useState<string[]>([]);

  const onMouseDown = useOverlayDrag();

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
        "flex flex-col justify-end gap-1 w-screen h-screen px-4 py-3 m-0 box-border overflow-hidden cursor-move",
      onMouseDown,
    },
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
  );
};

export default TranslationOverlay;
