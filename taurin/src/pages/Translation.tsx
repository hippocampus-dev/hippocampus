import { ArrowLeftIcon } from "@heroicons/react/24/outline";
import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";
import { getCurrentWindow, LogicalSize } from "@tauri-apps/api/window";
import { message } from "@tauri-apps/plugin-dialog";
import { h } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";
import { Link } from "preact-router";
import HideButton from "../components/HideButton.tsx";
import useWindowDrag from "../hooks/useWindowDrag.ts";
import { describeCommandError } from "../ipc/error.ts";
import type { RealtimeTranslationDelta } from "../ipc/types/realtime_translation.gen";
import { splitSentences } from "../sentences.ts";

const MAX_SOURCE_CONTEXT_LENGTH = 1000;

const Translation = ({}) => {
  const [isRunning, setIsRunning] = useState(false);
  const [source, setSource] = useState<string>("");
  const [translation, setTranslation] = useState<string>("");
  const [annotations, setAnnotations] = useState<Record<string, string>>({});
  const requested = useRef(new Set<string>());
  const ref = useRef<HTMLDivElement | null>(null);
  const sourceContainerRef = useRef<HTMLDivElement | null>(null);
  const translationContainerRef = useRef<HTMLDivElement | null>(null);
  const sourceFollowing = useRef(true);
  const translationFollowing = useRef(true);

  const dragHandlers = useWindowDrag();

  useEffect(() => {
    (async () => {
      const current = getCurrentWindow();
      await current.setSize(
        new LogicalSize(ref.current?.offsetWidth!, ref.current?.offsetHeight!),
      );
    })();
  }, []);

  useEffect(() => {
    const removeEventListeners: UnlistenFn[] = [];

    (async () => {
      removeEventListeners.push(
        await listen<RealtimeTranslationDelta>(
          "realtime-translation-delta",
          (event) => {
            const { kind, delta } = event.payload;
            if (kind === "Source") {
              setSource((source) => source + delta);
            } else {
              setTranslation((translation) => translation + delta);
            }
          },
        ),
      );
      removeEventListeners.push(
        await listen("realtime-translation-stopped", () => {
          setIsRunning(false);
        }),
      );
    })();

    return () => {
      removeEventListeners.forEach((removeEventListener) =>
        removeEventListener(),
      );
    };
  }, []);

  useEffect(() => {
    if (sourceContainerRef.current && sourceFollowing.current) {
      sourceContainerRef.current.scrollTop =
        sourceContainerRef.current.scrollHeight;
    }
  }, [source]);

  useEffect(() => {
    if (translationContainerRef.current && translationFollowing.current) {
      translationContainerRef.current.scrollTop =
        translationContainerRef.current.scrollHeight;
    }

    for (const sentence of splitSentences(translation)
      .slice(0, -1)
      .map((s) => s.trim())) {
      if (requested.current.has(sentence)) continue;
      requested.current.add(sentence);
      (async () => {
        const annotation = await invoke<string | null>("annotate_translation", {
          sentence,
          context: source.slice(-MAX_SOURCE_CONTEXT_LENGTH),
        });
        if (annotation === null) return;
        setAnnotations((annotations) => ({
          ...annotations,
          [sentence]: annotation,
        }));
      })();
    }
  }, [translation]);

  const handleStart = async () => {
    if (isRunning) return;

    try {
      await invoke("start_realtime_translation");

      setIsRunning(true);
    } catch (e) {
      await message(describeCommandError(e));
    }
  };

  const handleStop = async () => {
    if (!isRunning) return;

    try {
      await invoke("stop_realtime_translation");

      setIsRunning(false);
    } catch (e) {
      await message(describeCommandError(e));
    }
  };

  const isAtBottom = (element: HTMLDivElement) =>
    element.scrollHeight - element.scrollTop - element.clientHeight < 2;

  const handleClear = () => {
    sourceFollowing.current = true;
    translationFollowing.current = true;
    requested.current.clear();
    setAnnotations({});
    setSource("");
    setTranslation("");
  };

  return h(
    "div",
    {
      ref,
      class: "flex flex-col items-center bg-gray-100 p-6 space-y-4 h-full",
      ...dragHandlers,
    },
    [
      h("div", { class: "flex items-center w-full mt-4", ...dragHandlers }, [
        h(
          Link,
          {
            href: "/",
            "aria-label": "Back",
            class: "text-gray-600 hover:text-gray-900",
            "data-native": "",
          },
          [h(ArrowLeftIcon, { class: "size-6", "aria-hidden": "true" })],
        ),
        h("h1", { class: "ml-4 text-xl font-bold" }, "Realtime Translation"),
        h(HideButton, { class: "ml-auto" }),
      ]),
      h("div", { class: "w-full mt-4 flex space-x-4", ...dragHandlers }, [
        h(
          "button",
          {
            onClick: handleStart,
            disabled: isRunning,
            class: `bg-green-700 hover:bg-green-800 text-white font-bold py-2 px-4 rounded ${isRunning ? "opacity-50 cursor-not-allowed" : ""}`,
          },
          "Start",
        ),
        h(
          "button",
          {
            onClick: handleStop,
            disabled: !isRunning,
            class: `bg-red-600 hover:bg-red-700 text-white font-bold py-2 px-4 rounded ${!isRunning ? "opacity-50 cursor-not-allowed" : ""}`,
          },
          "Stop",
        ),
        h(
          "button",
          {
            onClick: handleClear,
            class:
              "bg-blue-600 hover:bg-blue-700 text-white font-bold py-2 px-4 rounded",
          },
          "Clear",
        ),
      ]),
      h(
        "div",
        {
          class:
            "w-full mt-4 bg-white p-4 rounded-md shadow-md h-96 flex flex-col",
        },
        [
          h("h2", { class: "text-lg font-semibold mb-2" }, "Result"),
          source.length === 0 && translation.length === 0
            ? h(
                "p",
                { class: "text-gray-500 italic" },
                "No content yet. Click Start to begin.",
              )
            : h("div", { class: "grid grid-cols-2 gap-4 flex-1 min-h-0" }, [
                h(
                  "div",
                  {
                    ref: sourceContainerRef,
                    // WebKitGTK does not make a scroll container focusable, so the keyboard could not scroll it
                    tabIndex: 0,
                    "aria-label": "Source",
                    onScroll: (event: Event) => {
                      sourceFollowing.current = isAtBottom(
                        event.currentTarget as HTMLDivElement,
                      );
                    },
                    class:
                      "overflow-y-auto whitespace-pre-wrap break-words font-mono text-medium text-gray-500",
                  },
                  source,
                ),
                h(
                  "div",
                  {
                    ref: translationContainerRef,
                    tabIndex: 0,
                    "aria-label": "Translation",
                    onScroll: (event: Event) => {
                      translationFollowing.current = isAtBottom(
                        event.currentTarget as HTMLDivElement,
                      );
                    },
                    class:
                      "overflow-y-auto whitespace-pre-wrap break-words font-mono text-medium",
                  },
                  splitSentences(translation).map((sentence, index) => {
                    const annotation = annotations[sentence.trim()];
                    return h(
                      "span",
                      {
                        key: index,
                        title: annotation,
                        tabIndex: annotation === undefined ? undefined : 0,
                        class:
                          annotation === undefined
                            ? ""
                            : "group underline decoration-dotted decoration-2 decoration-blue-600 underline-offset-4 cursor-help",
                      },
                      [
                        sentence,
                        annotation !== undefined &&
                          h(
                            "span",
                            {
                              class:
                                "sr-only group-focus-visible:not-sr-only text-blue-700",
                            },
                            ` (${annotation})`,
                          ),
                      ],
                    );
                  }),
                ),
              ]),
        ],
      ),
    ],
  );
};

export default Translation;
