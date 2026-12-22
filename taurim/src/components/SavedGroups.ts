import { h } from "preact";
import { useState } from "preact/hooks";
import { useModalDialog } from "../hooks/useModalDialog";
import {
  deleteSavedGroup,
  loadGroup,
  saveCurrentGroup,
  savedGroups,
  timerGroup,
} from "../state/timerState";
import { formatTime, type SavedGroup } from "../types/timer";

export function SavedGroups() {
  const [showSaveModal, setShowSaveModal] = useState(false);
  const [groupName, setGroupName] = useState("");
  const dialogRef = useModalDialog(showSaveModal, () =>
    setShowSaveModal(false),
  );

  const groups = savedGroups.value;
  const canSave = timerGroup.value.timers.length > 0;

  const handleSave = () => {
    if (groupName.trim()) {
      saveCurrentGroup(groupName.trim());
      setGroupName("");
      setShowSaveModal(false);
    }
  };

  return h(
    "div",
    { className: "flex flex-col gap-4 flex-1 min-h-0" },
    h(
      "div",
      { className: "flex items-center justify-between flex-shrink-0" },
      h(
        "h2",
        { className: "text-lg font-semibold text-white" },
        "Saved Groups",
      ),
      canSave &&
        h(
          "button",
          {
            onClick: () => setShowSaveModal(true),
            className: `
          px-3 py-1 rounded-lg text-sm
          bg-black/10 hover:bg-black/20
          text-white border border-white/20
          transition-colors
        `,
          },
          "Save Current",
        ),
    ),
    groups.length === 0
      ? h(
          "p",
          { className: "text-white text-sm text-center py-4" },
          "No saved groups yet",
        )
      : h(
          "div",
          {
            className:
              "flex flex-col gap-2 flex-1 overflow-y-auto min-h-0 overscroll-contain",
            style: { WebkitOverflowScrolling: "touch" },
          },
          groups.map((group: SavedGroup) =>
            h(
              "div",
              {
                key: group.id,
                className: `
                flex items-center justify-between pr-3 rounded-lg
                bg-black/10 hover:bg-black/15
                transition-colors
              `,
              },
              h(
                "button",
                {
                  type: "button",
                  className: "flex flex-col flex-1 p-3 text-left",
                  onClick: () => loadGroup(group),
                },
                h("span", { className: "text-white font-medium" }, group.name),
                h(
                  "span",
                  { className: "text-white/90 text-xs" },
                  group.durations
                    .map((d: number) => formatTime(d))
                    .join(" \u2192 "),
                ),
              ),
              h(
                "button",
                {
                  onClick: (event: Event) => {
                    event.stopPropagation();
                    deleteSavedGroup(group.id);
                  },
                  "aria-label": `Delete ${group.name}`,
                  className: `
                  w-6 h-6 rounded-full
                  bg-red-500/30 hover:bg-red-500/50
                  text-white text-sm
                  transition-colors
                `,
                },
                "\u00d7",
              ),
            ),
          ),
        ),
    showSaveModal &&
      h(
        "div",
        {
          className: `
        fixed inset-0 bg-black/50 backdrop-blur-sm
        flex items-center justify-center z-50
      `,
          onClick: () => setShowSaveModal(false),
        },
        h(
          "div",
          {
            ref: dialogRef,
            role: "dialog",
            "aria-modal": "true",
            "aria-labelledby": "save-group-title",
            className: `
          bg-white/20 backdrop-blur-lg rounded-2xl p-6
          border border-white/30 shadow-2xl
          min-w-72
        `,
            onClick: (event: Event) => event.stopPropagation(),
          },
          h(
            "h3",
            {
              id: "save-group-title",
              className: "text-white text-lg font-semibold mb-4",
            },
            "Save Timer Group",
          ),
          h("input", {
            type: "text",
            value: groupName,
            onInput: (event: Event) =>
              setGroupName((event.target as HTMLInputElement).value),
            placeholder: "Group name",
            "aria-label": "Group name",
            className: `
            w-full px-4 py-2 rounded-lg mb-4
            bg-black/10 border border-white/30
            text-white placeholder-white/80
            focus:outline-2 focus:outline-offset-2 focus:outline-white
          `,
            onKeyDown: (event: KeyboardEvent) => {
              if (event.key === "Enter") handleSave();
            },
          }),
          h(
            "div",
            { className: "flex gap-3 justify-end" },
            h(
              "button",
              {
                onClick: () => setShowSaveModal(false),
                className: `
              px-4 py-2 rounded-lg
              bg-black/10 hover:bg-black/20
              text-white transition-colors
            `,
              },
              "Cancel",
            ),
            h(
              "button",
              {
                onClick: handleSave,
                disabled: !groupName.trim(),
                className: `
              px-4 py-2 rounded-lg
              bg-white text-primary-dark font-medium
              disabled:opacity-50
              transition-colors
            `,
              },
              "Save",
            ),
          ),
        ),
      ),
  );
}
