import { h } from "preact";
import { isAndroid } from "../services/timerService";
import { AutoUpdate } from "./AutoUpdate";
import { SavedGroups } from "./SavedGroups";
import { TimerView } from "./TimerView";
import { VoiceIndicator } from "./VoiceIndicator";
import { WakeOnLan } from "./WakeOnLan";

export function App() {
  const handleTimerComplete = async () => {
    if ("vibrate" in navigator) {
      navigator.vibrate([200, 100, 200]);
    }
  };

  return h(
    "div",
    {
      className: "h-full flex flex-col p-6 text-white overflow-hidden",
    },
    h(
      "header",
      { className: "text-center mb-8 relative" },
      h("h1", { className: "text-2xl font-bold" }, "Taurim Timer"),
      h(VoiceIndicator, {}),
    ),
    h(
      "main",
      {
        className: "flex-1 flex flex-col gap-6 max-w-md mx-auto w-full min-h-0",
      },
      h(
        "div",
        { className: "flex-shrink-0 pt-8" },
        h(TimerView, { onTimerComplete: handleTimerComplete }),
      ),
      h(
        "div",
        { className: "flex-1 min-h-0 flex flex-col" },
        h("hr", { className: "border-white/20 flex-shrink-0 mb-6" }),
        h(SavedGroups, {}),
      ),
      isAndroid() &&
        h(
          "div",
          { className: "flex-shrink-0 flex flex-col" },
          h("hr", { className: "border-white/20 flex-shrink-0 mb-6" }),
          h(WakeOnLan, {}),
        ),
    ),
    isAndroid() && h(AutoUpdate, {}),
  );
}
