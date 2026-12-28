import { getCurrentWindow } from "@tauri-apps/api/window";
import usePressOrDrag from "./usePressOrDrag.ts";

// data-tauri-drag-region would also maximize on a double click, since tao's is_maximizable is always true on Linux: https://github.com/tauri-apps/tao/blob/tao-v0.35.3/src/platform_impl/linux/window.rs
const useWindowDrag = () => {
  const dragHandlers = usePressOrDrag(
    () => {},
    () => {
      getCurrentWindow().startDragging();
    },
  );

  return {
    ...dragHandlers,
    onMouseDown: (event: MouseEvent) => {
      if (event.target !== event.currentTarget) return;
      // The button release goes to the window manager, so a text selection started here would never end
      event.preventDefault();
      dragHandlers.onMouseDown(event);
    },
  };
};

export default useWindowDrag;
