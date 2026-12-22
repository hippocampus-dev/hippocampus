import { h } from "preact";
import { useEffect, useState } from "preact/hooks";
import { useModalDialog } from "../hooks/useModalDialog";
import { installUpdate, waitForUpdate } from "../services/autoUpdateService";
import { isAlarmPlaying, timerGroup } from "../state/timerState";

export function AutoUpdate() {
  const [version, setVersion] = useState<string | null>(null);
  const [dismissed, setDismissed] = useState(false);
  const [installing, setInstalling] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    waitForUpdate()
      .then(setVersion)
      .catch(() => {});
  }, []);

  const status = timerGroup.value.status;
  // Installing an update kills the app's processes: https://developer.android.com/reference/android/content/pm/PackageInstaller.SessionParams#setDontKillApp(boolean)
  const isBusy =
    status === "running" || status === "paused" || isAlarmPlaying.value;
  const dialogRef = useModalDialog(
    version !== null && !dismissed && !isBusy,
    () => setDismissed(true),
  );

  if (version === null || dismissed || isBusy) {
    return null;
  }

  const handleUpdate = async () => {
    setInstalling(true);
    setError(null);
    try {
      await installUpdate();
    } catch (installError) {
      setError(String(installError));
      setInstalling(false);
    }
  };

  return h(
    "div",
    {
      className: `
        fixed inset-0 bg-black/50 backdrop-blur-sm
        flex items-center justify-center z-50
      `,
      onClick: () => setDismissed(true),
    },
    h(
      "div",
      {
        ref: dialogRef,
        role: "dialog",
        "aria-modal": "true",
        "aria-labelledby": "update-title",
        className: `
          bg-white/20 backdrop-blur-lg rounded-2xl p-6
          border border-white/30 shadow-2xl
          min-w-72 max-w-sm mx-6
        `,
        onClick: (event: Event) => event.stopPropagation(),
      },
      h(
        "h3",
        {
          id: "update-title",
          className: "text-white text-lg font-semibold mb-2",
        },
        "Update Available",
      ),
      h(
        "p",
        { className: "text-white/80 text-sm mb-4" },
        `Version ${version} is ready to install. Installing will close the app.`,
      ),
      error !== null &&
        h("p", { className: "text-red-100 text-xs mb-4 break-words" }, error),
      h(
        "div",
        { className: "flex gap-3 justify-end" },
        h(
          "button",
          {
            onClick: () => setDismissed(true),
            className: `
              px-4 py-2 rounded-lg
              bg-black/10 hover:bg-black/20
              text-white transition-colors
            `,
          },
          "Later",
        ),
        h(
          "button",
          {
            onClick: handleUpdate,
            disabled: installing,
            className: `
              px-4 py-2 rounded-lg
              bg-white text-primary-dark font-medium
              disabled:opacity-50
              transition-colors
            `,
          },
          installing ? "Updating..." : "Update",
        ),
      ),
    ),
  );
}
