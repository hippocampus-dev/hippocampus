import { useRef } from "preact/hooks";

const DRAG_THRESHOLD = 4;

const usePressOrDrag = (press: () => void, drag: () => void) => {
  const pressedAt = useRef<{ x: number; y: number } | null>(null);

  return {
    // https://w3c.github.io/uievents/#event-type-click: detail is 0 for a click activated from the keyboard, which onMouseUp never sees
    onClick: (event: MouseEvent) => {
      if (event.detail !== 0) return;
      press();
    },
    // startDragging calls GTK's begin_move_drag (tao src/platform_impl/linux/event_loop.rs), after which the button release goes to the window manager and no click reaches the webview
    onMouseDown: (event: MouseEvent) => {
      if (event.button !== 0) {
        return;
      }
      event.stopPropagation();
      pressedAt.current = {
        x: event.screenX,
        y: event.screenY,
      };
    },
    onMouseMove: (event: MouseEvent) => {
      if (pressedAt.current === null) return;
      if ((event.buttons & 1) === 0) {
        pressedAt.current = null;
        return;
      }
      if (
        Math.hypot(
          event.screenX - pressedAt.current.x,
          event.screenY - pressedAt.current.y,
        ) >= DRAG_THRESHOLD
      ) {
        pressedAt.current = null;
        drag();
      }
    },
    onMouseUp: () => {
      if (pressedAt.current === null) return;
      pressedAt.current = null;
      press();
    },
    onMouseLeave: (event: MouseEvent) => {
      if (pressedAt.current === null) return;
      pressedAt.current = null;
      if ((event.buttons & 1) === 0) return;
      drag();
    },
  };
};

export default usePressOrDrag;
