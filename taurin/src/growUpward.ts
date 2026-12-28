import {
  currentMonitor,
  getCurrentWindow,
  PhysicalPosition,
  primaryMonitor,
} from "@tauri-apps/api/window";
import type { RefObject } from "preact";

// shift is how many physical pixels the window currently sits above its saved position, and growth is in CSS pixels
export async function growUpward(shift: RefObject<number>, growth: number) {
  const current = getCurrentWindow();
  // GTK drops a window's position when it is hidden: https://github.com/GNOME/gtk/blob/gtk-3-24/gtk/gtkwindow.c
  if (!(await current.isVisible())) {
    shift.current = 0;
    return;
  }

  const position = await current.outerPosition();
  const top = position.y + (shift.current ?? 0);
  const monitor = (await currentMonitor()) ?? (await primaryMonitor());
  shift.current = Math.round(
    Math.min(
      growth * window.devicePixelRatio,
      Math.max(0, top - (monitor === null ? top : monitor.workArea.position.y)),
    ),
  );
  // Moving the window to where it already is ends a drag in progress
  if (top - shift.current !== position.y) {
    await current.setPosition(
      new PhysicalPosition(position.x, top - shift.current),
    );
  }
}
