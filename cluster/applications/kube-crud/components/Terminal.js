import { h } from "https://cdn.skypack.dev/preact@10.22.1";
import {
  useEffect,
  useRef,
} from "https://cdn.skypack.dev/preact@10.22.1/hooks";
import { Terminal as XTerm } from "https://cdn.jsdelivr.net/npm/@xterm/xterm@5.5.0/+esm";
import { FitAddon } from "https://cdn.jsdelivr.net/npm/@xterm/addon-fit@0.10.0/+esm";

import { WS_HOST } from "../constants/host.js";

const Terminal = ({ namespace, pod, container }) => {
  const containerRef = useRef(null);

  useEffect(() => {
    if (containerRef.current === null) {
      return;
    }

    const term = new XTerm({ convertEol: true, screenReaderMode: true });
    term.attachCustomKeyEventHandler(
      (event) => !(event.key === "Tab" && event.shiftKey),
    );
    const fitAddon = new FitAddon();
    term.loadAddon(fitAddon);
    term.open(containerRef.current);
    fitAddon.fit();

    const searchParameters = new URLSearchParams();
    if (container !== undefined && container !== "") {
      searchParameters.set("container", container);
    }
    const query = searchParameters.toString();
    const url = `${WS_HOST}/${namespace}/core/v1/pod/${pod}/exec${query === "" ? "" : `?${query}`}`;
    const webSocket = new WebSocket(url);

    webSocket.addEventListener("open", () => {
      webSocket.send(
        JSON.stringify({
          type: "resize",
          cols: term.cols,
          rows: term.rows,
        }),
      );
    });

    webSocket.addEventListener("message", (event) => {
      let payload = null;
      try {
        payload = JSON.parse(event.data);
      } catch {
        return;
      }
      if (payload.type === "stdout" || payload.type === "stderr") {
        term.write(payload.data);
      } else if (payload.type === "exit") {
        term.writeln(`\r\n[exited ${payload.code}]`);
        webSocket.close();
      }
    });

    const onData = term.onData((data) => {
      if (webSocket.readyState === WebSocket.OPEN) {
        webSocket.send(JSON.stringify({ type: "stdin", data }));
      }
    });

    const onResize = term.onResize(({ cols, rows }) => {
      if (webSocket.readyState === WebSocket.OPEN) {
        webSocket.send(JSON.stringify({ type: "resize", cols, rows }));
      }
    });

    const resizeObserver = new ResizeObserver(() => fitAddon.fit());
    resizeObserver.observe(containerRef.current);

    return () => {
      resizeObserver.disconnect();
      onData.dispose();
      onResize.dispose();
      webSocket.close();
      term.dispose();
    };
  }, [namespace, pod, container]);

  return h("div", { class: "flex flex-col space-y-2 w-full" }, [
    h("div", {
      ref: containerRef,
      class: "bg-black p-2 rounded w-full",
      style: "height: 24rem;",
    }),
    h(
      "p",
      { class: "text-sm" },
      "Press Shift+Tab to move focus out of the terminal.",
    ),
  ]);
};

export default Terminal;
