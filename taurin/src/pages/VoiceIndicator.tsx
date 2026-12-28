import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";
import {
  currentMonitor,
  getCurrentWindow,
  LogicalSize,
  PhysicalPosition,
  primaryMonitor,
} from "@tauri-apps/api/window";
import { h } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";
import useOverlayDrag from "../hooks/useOverlayDrag.ts";
import usePressOrDrag from "../hooks/usePressOrDrag.ts";
import type { VoiceInputCandidate } from "../ipc/types/voice_input.gen";

type VoiceInputState =
  | "idle"
  | "starting"
  | "recording"
  | "processing"
  | "reviewing";

const VoiceIndicator = ({}) => {
  const [state, setState] = useState<VoiceInputState>("starting");
  const [candidate, setCandidate] = useState<VoiceInputCandidate | null>(null);

  const ref = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const removeEventListeners: UnlistenFn[] = [];

    (async () => {
      removeEventListeners.push(
        await listen<string>("voice-input-state", (event) => {
          setState(event.payload as VoiceInputState);
          if (event.payload === "idle") {
            setCandidate(null);
          }
        }),
      );
      removeEventListeners.push(
        await listen<VoiceInputCandidate>("voice-input-candidate", (event) => {
          setCandidate(event.payload);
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
    (async () => {
      const current = getCurrentWindow();
      if (candidate !== null) {
        const position = await current.outerPosition();
        const monitor = (await currentMonitor()) ?? (await primaryMonitor());
        const height =
          (ref.current?.offsetHeight ?? 0) * window.devicePixelRatio;
        if (monitor !== null) {
          const { position: origin, size } = monitor.workArea;
          const bottom = Math.round(origin.y + size.height - height);
          if (position.y > bottom) {
            await current.setPosition(
              new PhysicalPosition(position.x, Math.max(origin.y, bottom)),
            );
          }
        }
      }
      await current.setSize(
        new LogicalSize(ref.current?.offsetWidth!, ref.current?.offsetHeight!),
      );
    })();
  }, [state, candidate]);

  const label =
    state === "starting"
      ? "Starting..."
      : state === "recording"
        ? "Recording..."
        : state === "processing"
          ? "Processing..."
          : state === "reviewing"
            ? candidate?.revisable
              ? "y: accept / n: reject / r: revise"
              : "y: accept / n: reject"
            : "";

  const stoppable = state === "starting" || state === "recording";

  const handlers = usePressOrDrag(() => {
    if (stoppable) invoke("stop_voice_input");
  }, useOverlayDrag());

  return h(
    stoppable ? "button" : "div",
    {
      ref: ref,
      type: stoppable ? "button" : undefined,
      class: `flex flex-col justify-center gap-2 w-max min-w-[200px] max-w-[400px] min-h-[56px] bg-gray-800 px-4 py-2 m-0 box-border text-left select-none ${stoppable ? "cursor-pointer" : "cursor-move"}`,
      ...handlers,
    },
    [
      candidate === null
        ? null
        : h(
            "span",
            { class: "text-white text-sm whitespace-pre-wrap break-words" },
            candidate.text,
          ),
      h("span", { class: "flex items-center justify-center gap-2" }, [
        state === "recording" &&
          h("span", {
            class:
              "w-3 h-3 bg-red-500 rounded-full animate-[recording-pulse_1.5s_infinite]",
          }),
        state === "processing" &&
          h("span", {
            class:
              "w-4 h-4 border-2 border-gray-300 border-t-blue-500 rounded-full animate-spin",
          }),
        h(
          "span",
          {
            class: `text-sm ${state === "reviewing" ? "text-gray-400" : "text-white"}`,
          },
          label,
        ),
      ]),
    ],
  );
};

export default VoiceIndicator;
