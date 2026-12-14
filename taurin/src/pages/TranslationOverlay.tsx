import { listen, type UnlistenFn } from "@tauri-apps/api/event";
import { h } from "preact";
import { useEffect, useState } from "preact/hooks";
import useOverlayDrag from "../hooks/useOverlayDrag.ts";
import type { RealtimeTranslationDelta } from "../ipc/types/realtime_translation.gen";

const PARAGRAPH_GAP = 1000;
const MAX_TRANSLATION_PARAGRAPHS = 3;

type Paragraph = {
  text: string;
  elapsed: number | null;
};

const append = (
  paragraphs: Paragraph[],
  delta: string,
  elapsed: number | null,
  limit: number,
) => {
  const last = paragraphs[paragraphs.length - 1];
  if (
    last === undefined ||
    (elapsed !== null &&
      last.elapsed !== null &&
      elapsed - last.elapsed >= PARAGRAPH_GAP)
  ) {
    return [...paragraphs, { text: delta.trimStart(), elapsed }].slice(-limit);
  }
  return [
    ...paragraphs.slice(0, -1),
    { text: last.text + delta, elapsed: elapsed ?? last.elapsed },
  ];
};

const TranslationOverlay = ({}) => {
  const [source, setSource] = useState<Paragraph[]>([]);
  const [translation, setTranslation] = useState<Paragraph[]>([]);

  const onMouseDown = useOverlayDrag();

  useEffect(() => {
    const removeEventListeners: UnlistenFn[] = [];

    (async () => {
      removeEventListeners.push(
        await listen("realtime-translation-started", () => {
          setSource([]);
          setTranslation([]);
        }),
      );
      removeEventListeners.push(
        await listen<RealtimeTranslationDelta>(
          "realtime-translation-delta",
          (event) => {
            const { kind, delta, elapsed_ms } = event.payload;
            if (kind === "Source") {
              setSource((paragraphs) =>
                append(paragraphs, delta, elapsed_ms, 1),
              );
            } else {
              setTranslation((paragraphs) =>
                append(
                  paragraphs,
                  delta,
                  elapsed_ms,
                  MAX_TRANSLATION_PARAGRAPHS,
                ),
              );
            }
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
        "flex flex-col gap-2 w-screen h-screen bg-gray-800 px-4 py-3 m-0 box-border overflow-hidden cursor-move",
      onMouseDown,
    },
    [
      h(
        "div",
        {
          class:
            "flex flex-col justify-end shrink-0 max-h-10 overflow-hidden text-gray-400 text-sm",
        },
        h("p", { class: "break-words" }, source[source.length - 1]?.text ?? ""),
      ),
      h(
        "div",
        {
          class:
            "flex flex-col justify-end gap-1 flex-1 min-h-0 overflow-hidden",
        },
        translation.length === 0
          ? h("p", { class: "text-gray-400 text-sm" }, "Listening...")
          : translation.map((paragraph, index) =>
              h(
                "p",
                {
                  key: index,
                  class: `break-words ${index === translation.length - 1 ? "text-white text-lg font-semibold" : "text-gray-400 text-base"}`,
                },
                paragraph.text,
              ),
            ),
      ),
    ],
  );
};

export default TranslationOverlay;
