import {
  ClockIcon,
  MusicalNoteIcon,
  PauseIcon,
} from "@heroicons/react/24/solid";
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
import { describeCommandError } from "../ipc/error.ts";
import type {
  CurrentlyPlaying,
  RecentlyPlayedTracks,
} from "../ipc/types/spotify.gen";

const POLL_INTERVAL = 10000;
const PROGRESS_TICK_INTERVAL = 1000;
const MAX_RETRIES = 60;
const RETRY_INTERVAL = 60000;
const DRAG_THRESHOLD = 4;

const formatDuration = (milliseconds: number): string => {
  const totalSeconds = Math.floor(milliseconds / 1000);
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
};

const formatPlayedAt = (playedAt: string): string => {
  const date = new Date(playedAt);
  return date.toDateString() === new Date().toDateString()
    ? date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : date.toLocaleDateString([], { month: "numeric", day: "numeric" });
};

const Spotify = ({}) => {
  const [currentlyPlaying, setCurrentlyPlaying] =
    useState<CurrentlyPlaying | null>(null);
  const [progressMilliseconds, setProgressMilliseconds] = useState<
    number | null
  >(null);
  const [error, setError] = useState<string | null>(null);
  const [failedImageUrl, setFailedImageUrl] = useState<string | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [recentlyPlayed, setRecentlyPlayed] = useState<RecentlyPlayedTracks>(
    [],
  );
  const [recentlyPlayedError, setRecentlyPlayedError] = useState<string | null>(
    null,
  );
  const pressedAt = useRef<{ x: number; y: number } | null>(null);
  const historyRequest = useRef(0);

  const ref = useRef<HTMLDivElement | null>(null);
  const historyRef = useRef<HTMLDivElement | null>(null);
  const shift = useRef(0);

  const onOverlayMouseDown = useOverlayDrag(shift);

  const anchorToTrack = () => {
    if (historyRef.current === null) return;
    shift.current = Math.round(
      historyRef.current.offsetHeight * window.devicePixelRatio,
    );
  };

  useEffect(() => {
    let timer = 0;
    let stopped = false;
    let retries = 0;
    let exhausted = false;
    let removeEventListener: UnlistenFn | undefined;

    const poll = async () => {
      let failed = false;
      try {
        const playing = await invoke<CurrentlyPlaying | null>(
          "get_spotify_currently_playing",
        );
        setCurrentlyPlaying(playing);
        if (playing === null) {
          historyRequest.current += 1;
          setHistoryOpen(false);
        }
        setProgressMilliseconds(
          playing === null ? null : playing.progress_milliseconds,
        );
        setError(null);
      } catch (e) {
        setCurrentlyPlaying(null);
        historyRequest.current += 1;
        setHistoryOpen(false);
        setProgressMilliseconds(null);
        setError(describeCommandError(e));
        failed = true;
      }

      if (stopped) return;
      if (!failed) {
        retries = 0;
        timer = window.setTimeout(poll, POLL_INTERVAL);
      } else if (
        retries < MAX_RETRIES &&
        // Retrying without a token would open the browser for sign-in again
        (await invoke<boolean>("has_spotify_token"))
      ) {
        retries += 1;
        timer = window.setTimeout(poll, RETRY_INTERVAL);
      } else {
        exhausted = true;
      }
    };

    (async () => {
      removeEventListener = await listen("spotify-enabled", () => {
        if (!exhausted) return;
        exhausted = false;
        retries = 0;
        poll();
      });
    })();

    poll();

    return () => {
      stopped = true;
      window.clearTimeout(timer);
      removeEventListener?.();
    };
  }, []);

  useEffect(() => {
    if (
      currentlyPlaying === null ||
      !currentlyPlaying.is_playing ||
      currentlyPlaying.progress_milliseconds === null
    ) {
      return;
    }

    const startedAt = Date.now();
    const baseProgress = currentlyPlaying.progress_milliseconds;
    const duration = currentlyPlaying.duration_milliseconds;
    const interval = window.setInterval(() => {
      setProgressMilliseconds(
        Math.min(baseProgress + (Date.now() - startedAt), duration),
      );
    }, PROGRESS_TICK_INTERVAL);

    return () => {
      window.clearInterval(interval);
    };
  }, [currentlyPlaying]);

  useEffect(() => {
    (async () => {
      const current = getCurrentWindow();
      // GTK drops a window's position when it is hidden: https://github.com/GNOME/gtk/blob/gtk-3-24/gtk/gtkwindow.c
      if (await current.isVisible()) {
        const position = await current.outerPosition();
        const top = position.y + shift.current;
        const monitor = (await currentMonitor()) ?? (await primaryMonitor());
        const height =
          (historyRef.current?.offsetHeight ?? 0) * window.devicePixelRatio;
        shift.current = Math.round(
          Math.min(
            height,
            Math.max(0, top - (monitor === null ? top : monitor.position.y)),
          ),
        );
        await current.setPosition(
          new PhysicalPosition(position.x, top - shift.current),
        );
      } else {
        shift.current = 0;
      }
      await current.setSize(
        new LogicalSize(ref.current?.offsetWidth!, ref.current?.offsetHeight!),
      );
    })();
  }, [historyOpen]);

  useEffect(() => {
    let removeEventListener: UnlistenFn | undefined;

    (async () => {
      // place in src-tauri/src/commands/overlay.rs moves the window's top to the saved position
      removeEventListener = await listen("overlay-placed", () => {
        shift.current = 0;
        historyRequest.current += 1;
        setHistoryOpen(false);
      });
    })();

    return () => {
      removeEventListener?.();
    };
  }, []);

  const progressPercentage =
    currentlyPlaying !== null &&
    currentlyPlaying.duration_milliseconds > 0 &&
    progressMilliseconds !== null
      ? Math.min(
          100,
          (progressMilliseconds / currentlyPlaying.duration_milliseconds) * 100,
        )
      : 0;

  return h(
    "div",
    {
      class:
        "w-screen h-screen bg-gray-800 m-0 cursor-move select-none flex flex-col justify-end overflow-hidden",
      onMouseDown: (event: MouseEvent) => {
        anchorToTrack();
        onOverlayMouseDown(event);
      },
    },
    h("div", { ref: ref, class: "w-screen p-3 box-border flex flex-col" }, [
      historyOpen &&
        h(
          "div",
          { ref: historyRef, class: "flex flex-col pb-3" },
          recentlyPlayedError !== null
            ? [
                h(
                  "span",
                  { class: "text-white text-sm line-clamp-3 break-words" },
                  recentlyPlayedError,
                ),
              ]
            : recentlyPlayed.length === 0
              ? [
                  h(
                    "span",
                    { class: "text-gray-400 text-sm" },
                    "No recently played track",
                  ),
                ]
              : [...recentlyPlayed].reverse().map((recentlyPlayedTrack) =>
                  h(
                    recentlyPlayedTrack.url !== null ? "button" : "div",
                    {
                      key: recentlyPlayedTrack.played_at,
                      type:
                        recentlyPlayedTrack.url !== null ? "button" : undefined,
                      class: `flex items-center gap-2 py-0.5 text-left ${recentlyPlayedTrack.url !== null ? "cursor-pointer hover:bg-gray-700" : ""}`,
                      onMouseDown: (event: MouseEvent) => {
                        if (recentlyPlayedTrack.url !== null) {
                          event.stopPropagation();
                        }
                      },
                      onClick: () => {
                        if (recentlyPlayedTrack.url === null) return;
                        invoke("open_spotify_url", {
                          url: recentlyPlayedTrack.url,
                        });
                      },
                    },
                    [
                      h(
                        "span",
                        {
                          class: "text-gray-300 text-sm tabular-nums shrink-0",
                        },
                        formatPlayedAt(recentlyPlayedTrack.played_at),
                      ),
                      h(
                        "span",
                        { class: "text-white text-sm truncate" },
                        recentlyPlayedTrack.track,
                      ),
                      h(
                        "span",
                        { class: "text-gray-300 text-sm truncate" },
                        recentlyPlayedTrack.artists,
                      ),
                    ],
                  ),
                ),
        ),
      h(
        "div",
        { class: "h-18 flex items-center gap-3" },
        error !== null
          ? [
              h(
                "span",
                { class: "text-white text-sm line-clamp-3 break-words" },
                error,
              ),
            ]
          : currentlyPlaying === null
            ? []
            : [
                h(
                  currentlyPlaying.url !== null ? "button" : "div",
                  {
                    type: currentlyPlaying.url !== null ? "button" : undefined,
                    "aria-label":
                      currentlyPlaying.url !== null
                        ? `Open ${currentlyPlaying.track} in Spotify`
                        : undefined,
                    class: `relative size-18 shrink-0 rounded overflow-hidden bg-gray-700 flex items-center justify-center ${currentlyPlaying.url !== null ? "cursor-pointer" : ""}`,
                    // https://w3c.github.io/uievents/#event-type-click: detail is 0 for a click activated from the keyboard, which onMouseUp never sees
                    onClick: (event: MouseEvent) => {
                      if (event.detail !== 0) return;
                      invoke("open_spotify_url", { url: currentlyPlaying.url });
                    },
                    // startDragging calls GTK's begin_move_drag (tao src/platform_impl/linux/event_loop.rs), after which the button release goes to the window manager and no click reaches the webview
                    onMouseDown: (event: MouseEvent) => {
                      if (currentlyPlaying.url === null || event.button !== 0) {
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
                        anchorToTrack();
                        getCurrentWindow().startDragging();
                      }
                    },
                    onMouseUp: () => {
                      if (pressedAt.current === null) return;
                      pressedAt.current = null;
                      invoke("open_spotify_url", { url: currentlyPlaying.url });
                    },
                    onMouseLeave: (event: MouseEvent) => {
                      if (pressedAt.current === null) return;
                      pressedAt.current = null;
                      if ((event.buttons & 1) === 0) return;
                      anchorToTrack();
                      getCurrentWindow().startDragging();
                    },
                  },
                  [
                    currentlyPlaying.image_url !== null &&
                    failedImageUrl !== currentlyPlaying.image_url
                      ? h("img", {
                          src: currentlyPlaying.image_url,
                          alt:
                            currentlyPlaying.album !== ""
                              ? currentlyPlaying.album
                              : currentlyPlaying.track,
                          draggable: false,
                          onError: () =>
                            setFailedImageUrl(currentlyPlaying.image_url),
                          class: "size-full object-cover",
                        })
                      : h(MusicalNoteIcon, {
                          class: "size-8 text-gray-400",
                          "aria-hidden": "true",
                        }),
                    !currentlyPlaying.is_playing &&
                      h(
                        "div",
                        {
                          class:
                            "absolute inset-0 bg-black/50 flex items-center justify-center",
                        },
                        [
                          h(PauseIcon, {
                            class: "size-7 text-white",
                            "aria-hidden": "true",
                          }),
                        ],
                      ),
                  ],
                ),
                h(
                  "div",
                  {
                    class:
                      "min-w-0 flex-1 h-full flex flex-col justify-between",
                  },
                  [
                    h("div", { class: "min-w-0" }, [
                      h(
                        "div",
                        {
                          class:
                            "text-white text-base font-semibold leading-5 truncate",
                        },
                        currentlyPlaying.track,
                      ),
                      h(
                        "div",
                        { class: "text-gray-300 text-xs leading-4 truncate" },
                        currentlyPlaying.artists,
                      ),
                      currentlyPlaying.album !== "" &&
                        h(
                          "div",
                          { class: "text-gray-400 text-xs leading-4 truncate" },
                          currentlyPlaying.album,
                        ),
                    ]),
                    h("div", { class: "flex items-center gap-2" }, [
                      h(
                        "span",
                        {
                          class:
                            "text-gray-400 text-xs tabular-nums shrink-0 leading-none",
                        },
                        progressMilliseconds === null
                          ? "--:--"
                          : formatDuration(progressMilliseconds),
                      ),
                      h(
                        "div",
                        {
                          class:
                            "flex-1 h-1.5 bg-gray-600 rounded-full overflow-hidden",
                        },
                        [
                          h("div", {
                            class: `h-full rounded-full ${currentlyPlaying.is_playing ? "bg-green-500" : "bg-gray-400"}`,
                            style: { width: `${progressPercentage}%` },
                          }),
                        ],
                      ),
                      h(
                        "span",
                        {
                          class:
                            "text-gray-400 text-xs tabular-nums shrink-0 leading-none",
                        },
                        formatDuration(currentlyPlaying.duration_milliseconds),
                      ),
                    ]),
                  ],
                ),
                h(
                  "button",
                  {
                    type: "button",
                    title: "Recently Played",
                    "aria-expanded": historyOpen,
                    class: `self-start shrink-0 cursor-pointer hover:text-white ${historyOpen ? "text-white" : "text-gray-400"}`,
                    onMouseDown: (event: MouseEvent) => event.stopPropagation(),
                    onClick: async () => {
                      historyRequest.current += 1;
                      if (historyOpen) {
                        setHistoryOpen(false);
                        return;
                      }

                      const request = historyRequest.current;
                      try {
                        const tracks = await invoke<RecentlyPlayedTracks>(
                          "get_spotify_recently_played",
                        );
                        if (request !== historyRequest.current) return;
                        setRecentlyPlayed(tracks);
                        setRecentlyPlayedError(null);
                      } catch (e) {
                        if (request !== historyRequest.current) return;
                        setRecentlyPlayedError(describeCommandError(e));
                      }
                      setHistoryOpen(true);
                    },
                  },
                  [h(ClockIcon, { class: "size-5", "aria-hidden": "true" })],
                ),
              ],
      ),
    ]),
  );
};

export default Spotify;
