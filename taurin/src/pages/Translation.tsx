import { ArrowLeftIcon } from "@heroicons/react/24/outline";
import { invoke } from "@tauri-apps/api/core";
import { getCurrentWindow, LogicalSize } from "@tauri-apps/api/window";
import { message } from "@tauri-apps/plugin-dialog";
import { h } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";
import { Link } from "preact-router";
import HideButton from "../components/HideButton.tsx";
import { describeCommandError } from "../ipc/error.ts";

const Translation = ({}) => {
  const [isRunning, setIsRunning] = useState(false);
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    (async () => {
      const current = getCurrentWindow();
      await current.setSize(
        new LogicalSize(ref.current?.offsetWidth!, ref.current?.offsetHeight!),
      );
    })();
  }, []);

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

  return h(
    "div",
    {
      ref,
      class: "flex flex-col items-center bg-gray-100 p-6 space-y-4 h-full",
    },
    [
      h("div", { class: "flex items-center w-full mt-4" }, [
        h(
          Link,
          {
            href: "/",
            class: "text-gray-600 hover:text-gray-900",
            "data-native": "",
          },
          [h(ArrowLeftIcon, { class: "size-6", "aria-hidden": "true" })],
        ),
        h("h1", { class: "ml-4 text-xl font-bold" }, "Realtime Translation"),
        h(HideButton, { class: "ml-auto" }),
      ]),
      h("div", { class: "w-full mt-4 flex space-x-4" }, [
        h(
          "button",
          {
            onClick: handleStart,
            disabled: isRunning,
            class: `bg-green-600 hover:bg-green-700 text-white font-bold py-2 px-4 rounded ${isRunning ? "opacity-50 cursor-not-allowed" : ""}`,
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
      ]),
    ],
  );
};

export default Translation;
