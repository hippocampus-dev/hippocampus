import { useEffect, useRef } from "preact/hooks";

const FOCUSABLE = "button:not(:disabled), input:not(:disabled)";

// https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/
export function useModalDialog(open: boolean, onClose: () => void) {
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!open || dialog === null) return;

    const opener = document.activeElement;
    const focusable = () =>
      Array.from(dialog.querySelectorAll<HTMLElement>(FOCUSABLE));
    focusable()[0]?.focus();

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key !== "Tab") return;

      const elements = focusable();
      const first = elements[0];
      const last = elements[elements.length - 1];
      const active = document.activeElement;
      if (
        !dialog.contains(active) ||
        active === (event.shiftKey ? first : last)
      ) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      if (opener instanceof HTMLElement) opener.focus();
    };
  }, [open]);

  return ref;
}
