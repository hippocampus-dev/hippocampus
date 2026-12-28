import { ArrowLeftIcon } from "@heroicons/react/24/outline";
import { getVersion } from "@tauri-apps/api/app";
import { Channel, invoke } from "@tauri-apps/api/core";
import { getCurrentWindow, LogicalSize } from "@tauri-apps/api/window";
import { confirm, message } from "@tauri-apps/plugin-dialog";
import { locale } from "@tauri-apps/plugin-os";
import { h } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";
import { Link } from "preact-router";
import configuration from "../../src-tauri/tauri.conf.json";
import HideButton from "../components/HideButton.tsx";
import Input from "../components/Input.tsx";
import Select from "../components/Select.tsx";
import ShortcutSetting from "../components/Shortcut.tsx";
import Switch from "../components/Switch.tsx";
import useWindowDrag from "../hooks/useWindowDrag.ts";
import { describeCommandError, isCancelled } from "../ipc/error.ts";
import type { Settings as IPCSettings } from "../ipc/types/settings.gen";

const Settings = ({}) => {
  const [version, setVersion] = useState("");
  const [autoStart, setAutoStart] = useState<boolean | null>(null);
  const [autoUpdate, setAutoUpdate] = useState<boolean | null>(null);
  const [hotKey, setHotKey] = useState<string | null>(null);
  const [realtimeTranslationLanguage, setRealtimeTranslationLanguage] =
    useState<string | null>(null);
  const [voiceInputShortcut, setVoiceInputShortcut] = useState<string | null>(
    null,
  );
  const [voiceInputModel, setVoiceInputModel] = useState<string | null>(null);
  const [realtimeTranslationOverlay, setRealtimeTranslationOverlay] = useState<
    boolean | null
  >(null);
  const [realtimeTranslationFontSize, setRealtimeTranslationFontSize] =
    useState<string | null>(null);
  const [voiceInputLanguage, setVoiceInputLanguage] = useState<string | null>(
    null,
  );
  const [voiceInputPrompt, setVoiceInputPrompt] = useState<string | null>(null);
  const [voiceInputRewrite, setVoiceInputRewrite] = useState<boolean | null>(
    null,
  );
  const [voiceInputDevice, setVoiceInputDevice] = useState<string | null>(null);
  const [tmuxMonitorEnabled, setTmuxMonitorEnabled] = useState<boolean | null>(
    null,
  );
  const [tmuxMonitorFilter, setTmuxMonitorFilter] = useState<string | null>(
    null,
  );
  const [spotifyEnabled, setSpotifyEnabled] = useState<boolean | null>(null);
  const [modelDownloaded, setModelDownloaded] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [downloadProgress, setDownloadProgress] = useState(0);
  const [rewriteModelDownloaded, setRewriteModelDownloaded] = useState(false);
  const [rewriteDownloading, setRewriteDownloading] = useState(false);
  const [rewriteDownloadProgress, setRewriteDownloadProgress] = useState(0);
  const [updating, setUpdating] = useState(false);
  const [audioDevices, setAudioDevices] = useState<string[]>([]);

  const ref = useRef<HTMLDivElement | null>(null);
  const appliedAutoUpdate = useRef<boolean | null>(null);
  const appliedHotKey = useRef<string | null>(null);
  const appliedVoiceInputShortcut = useRef<string | null>(null);

  const dragHandlers = useWindowDrag();

  useEffect(() => {
    (async () => {
      const [settings, devices] = await Promise.all([
        invoke<IPCSettings>("get_settings"),
        invoke<string[]>("list_audio_input_devices").catch((e) => {
          console.error("Failed to list audio devices:", e);
          return [] as string[];
        }),
      ]);

      setAudioDevices(devices);

      settings.forEach((setting) => {
        switch (setting.handler_command) {
          case "handle_auto_start":
            setAutoStart(setting.current_value);
            break;
          case "handle_auto_update":
            appliedAutoUpdate.current = setting.current_value;
            setAutoUpdate(setting.current_value);
            break;
          case "handle_hot_key":
            appliedHotKey.current = setting.current_value;
            setHotKey(setting.current_value);
            break;
          case "handle_realtime_translation_language":
            setRealtimeTranslationLanguage(setting.current_value);
            break;
          case "handle_realtime_translation_overlay":
            setRealtimeTranslationOverlay(setting.current_value);
            break;
          case "handle_realtime_translation_font_size":
            setRealtimeTranslationFontSize(setting.current_value);
            break;
          case "handle_voice_input_shortcut":
            appliedVoiceInputShortcut.current = setting.current_value;
            setVoiceInputShortcut(setting.current_value);
            break;
          case "handle_voice_input_model":
            setVoiceInputModel(setting.current_value);
            break;
          case "handle_voice_input_language":
            setVoiceInputLanguage(setting.current_value);
            break;
          case "handle_voice_input_prompt":
            setVoiceInputPrompt(setting.current_value);
            break;
          case "handle_voice_input_rewrite":
            setVoiceInputRewrite(setting.current_value);
            break;
          case "handle_voice_input_device":
            setVoiceInputDevice(setting.current_value);
            break;
          case "handle_tmux_monitor_enabled":
            setTmuxMonitorEnabled(setting.current_value);
            break;
          case "handle_tmux_monitor_filter":
            setTmuxMonitorFilter(setting.current_value);
            break;
          case "handle_spotify_enabled":
            setSpotifyEnabled(setting.current_value);
            break;
        }
      });
    })();
  }, []);

  useEffect(() => {
    if (voiceInputModel === null) return;
    (async () => {
      try {
        const status: boolean = await invoke("get_whisper_model_status", {
          modelName: voiceInputModel,
        });
        setModelDownloaded(status);
      } catch (e) {
        console.error("Failed to check model status:", e);
      }
    })();
  }, [voiceInputModel]);

  useEffect(() => {
    if (!voiceInputRewrite) return;
    (async () => {
      try {
        const status: boolean = await invoke("get_rewrite_model_status");
        setRewriteModelDownloaded(status);
      } catch (e) {
        console.error("Failed to check rewrite model status:", e);
      }
    })();
  }, [voiceInputRewrite]);

  useEffect(() => {
    (async () => {
      const current = getCurrentWindow();
      await current.setSize(
        new LogicalSize(ref.current?.offsetWidth!, ref.current?.offsetHeight!),
      );
      const version = await getVersion();
      setVersion(version);
    })();
  }, []);

  useEffect(() => {
    if (autoStart === null) return;
    (async () => {
      await invoke("handle_auto_start", { value: autoStart });
    })();
  }, [autoStart]);

  useEffect(() => {
    if (autoUpdate === null) return;
    (async () => {
      // Turning it on can wait for the browser sign-in in auto_update::authorize
      const hidden = autoUpdate && !appliedAutoUpdate.current;
      if (hidden) {
        await getCurrentWindow().hide();
      }
      try {
        await invoke("handle_auto_update", { value: autoUpdate });
        appliedAutoUpdate.current = autoUpdate;
      } catch (e) {
        setAutoUpdate(false);
        if (hidden) {
          await getCurrentWindow().hide();
        }
        await message(describeCommandError(e), {
          title: "Auto Update",
          kind: "error",
        });
      }
      if (hidden) {
        await getCurrentWindow().show();
      }
    })();
  }, [autoUpdate]);

  useEffect(() => {
    if (hotKey === null) return;
    (async () => {
      try {
        await invoke("handle_hot_key", { value: hotKey });
        appliedHotKey.current = hotKey;
      } catch (e) {
        if (hotKey === appliedHotKey.current) return;
        setHotKey(appliedHotKey.current);
        await message(describeCommandError(e), {
          title: "Hot-key",
          kind: "error",
        });
      }
    })();
  }, [hotKey]);

  useEffect(() => {
    if (realtimeTranslationLanguage === null) return;
    (async () => {
      await invoke("handle_realtime_translation_language", {
        value: realtimeTranslationLanguage,
      });
    })();
  }, [realtimeTranslationLanguage]);

  useEffect(() => {
    if (realtimeTranslationOverlay === null) return;
    (async () => {
      await invoke("handle_realtime_translation_overlay", {
        value: realtimeTranslationOverlay,
      });
    })();
  }, [realtimeTranslationOverlay]);

  useEffect(() => {
    if (realtimeTranslationFontSize === null) return;
    (async () => {
      await invoke("handle_realtime_translation_font_size", {
        value: realtimeTranslationFontSize,
      });
    })();
  }, [realtimeTranslationFontSize]);

  useEffect(() => {
    if (voiceInputShortcut === null) return;
    (async () => {
      try {
        await invoke("handle_voice_input_shortcut", {
          value: voiceInputShortcut,
        });
        appliedVoiceInputShortcut.current = voiceInputShortcut;
      } catch (e) {
        if (voiceInputShortcut === appliedVoiceInputShortcut.current) return;
        setVoiceInputShortcut(appliedVoiceInputShortcut.current);
        await message(describeCommandError(e), {
          title: "Voice Input",
          kind: "error",
        });
      }
    })();
  }, [voiceInputShortcut]);

  useEffect(() => {
    if (voiceInputModel === null) return;
    (async () => {
      await invoke("handle_voice_input_model", { value: voiceInputModel });
    })();
  }, [voiceInputModel]);

  useEffect(() => {
    if (voiceInputLanguage === null) return;
    (async () => {
      await invoke("handle_voice_input_language", {
        value: voiceInputLanguage,
      });
    })();
  }, [voiceInputLanguage]);

  useEffect(() => {
    if (voiceInputPrompt === null) return;
    (async () => {
      await invoke("handle_voice_input_prompt", { value: voiceInputPrompt });
    })();
  }, [voiceInputPrompt]);

  useEffect(() => {
    if (voiceInputRewrite === null) return;
    (async () => {
      await invoke("handle_voice_input_rewrite", { value: voiceInputRewrite });
    })();
  }, [voiceInputRewrite]);

  useEffect(() => {
    if (voiceInputDevice === null) return;
    (async () => {
      await invoke("handle_voice_input_device", { value: voiceInputDevice });
    })();
  }, [voiceInputDevice]);

  useEffect(() => {
    if (tmuxMonitorEnabled === null) return;
    (async () => {
      await invoke("handle_tmux_monitor_enabled", {
        value: tmuxMonitorEnabled,
      });
    })();
  }, [tmuxMonitorEnabled]);

  useEffect(() => {
    if (tmuxMonitorFilter === null) return;
    (async () => {
      try {
        await invoke("handle_tmux_monitor_filter", {
          value: tmuxMonitorFilter,
        });
      } catch (e) {
        await message(describeCommandError(e), {
          title: "tmux Monitor",
          kind: "error",
        });
      }
    })();
  }, [tmuxMonitorFilter]);

  useEffect(() => {
    if (spotifyEnabled === null) return;
    (async () => {
      await invoke("handle_spotify_enabled", { value: spotifyEnabled });
    })();
  }, [spotifyEnabled]);

  const handleDownloadModel = async () => {
    if (!voiceInputModel || downloading) return;
    setDownloading(true);
    setDownloadProgress(0);
    try {
      const channel = new Channel<number>();
      channel.onmessage = (progress: number) => {
        setDownloadProgress(progress);
      };
      await invoke("download_whisper_model", {
        modelName: voiceInputModel,
        progressTx: channel,
      });
      setModelDownloaded(true);
    } catch (e) {
      if (!isCancelled(e)) {
        console.error("Failed to download model:", e);
      }
    } finally {
      setDownloading(false);
    }
  };

  const handleCancelDownloadModel = async () => {
    await invoke("cancel_download_whisper_model");
  };

  const handleDownloadRewriteModel = async () => {
    if (rewriteDownloading) return;
    setRewriteDownloading(true);
    setRewriteDownloadProgress(0);
    try {
      const channel = new Channel<number>();
      channel.onmessage = (progress: number) => {
        setRewriteDownloadProgress(progress);
      };
      await invoke("download_rewrite_model", { progressTx: channel });
      setRewriteModelDownloaded(true);
    } catch (e) {
      if (!isCancelled(e)) {
        console.error("Failed to download rewrite model:", e);
      }
    } finally {
      setRewriteDownloading(false);
    }
  };

  const handleCancelDownloadRewriteModel = async () => {
    await invoke("cancel_download_rewrite_model");
  };

  const handleResetWindowPositions = async () => {
    const current = getCurrentWindow();
    const center = async () => {
      // tauri-plugin-window-state writes its file only on RunEvent::Exit
      // tao refreshes the outer_position() that the plugin saves only on the GTK configure event that also emits onMoved
      const removeEventListener = await current.onMoved(async () => {
        removeEventListener();
        await invoke("save_window_state");
      });
      await current.center();
    };
    const width = configuration.app.windows[0].width;
    const size = (await current.innerSize()).toLogical(
      await current.scaleFactor(),
    );
    if (Math.round(size.width) === width) {
      await center();
    } else {
      // tauri-runtime-wry centers from tao's outer_size(), which tao refreshes only on the GTK configure event that also emits onResized
      const removeEventListener = await current.onResized(async () => {
        removeEventListener();
        await center();
      });
      await current.setSize(new LogicalSize(width, size.height));
    }
    await invoke("reset_overlay_positions");
  };

  const handleCheckForUpdates = async () => {
    setUpdating(true);
    await getCurrentWindow().hide();
    try {
      const updated: boolean = await invoke("check_for_updates");
      if (!updated) {
        await getCurrentWindow().hide();
        await message("taurin is up to date.", { title: "Auto Update" });
      }
    } catch (e) {
      await getCurrentWindow().hide();
      await message(describeCommandError(e), {
        title: "Auto Update",
        kind: "error",
      });
    } finally {
      setUpdating(false);
    }
    await getCurrentWindow().show();
  };

  return h(
    "div",
    {
      ref: ref,
      class: "flex flex-col items-center bg-gray-100 p-6 space-y-4 h-full",
      ...dragHandlers,
    },
    [
      h("div", { class: "flex items-center w-full mt-4", ...dragHandlers }, [
        h(
          Link,
          {
            href: "/",
            "aria-label": "Back",
            class: "text-gray-600 hover:text-gray-900",
            "data-native": "",
          },
          [h(ArrowLeftIcon, { class: "size-6", "aria-hidden": "true" })],
        ),
        h("span", { class: "ml-auto text-gray-600" }, version),
        h(HideButton, { class: "ml-4" }),
      ]),

      h(
        "div",
        {
          class:
            "relative flex flex-col items-center w-full max-h-160 overflow-y-auto space-y-4 p-1",
        },
        [
          h("div", { class: "w-full mt-6" }, [
            h(
              "h2",
              { class: "text-lg font-semibold mb-4 border-b pb-2" },
              "General",
            ),
            h("div", { class: "space-y-4" }, [
              h("div", { class: "mt-2" }, [
                h(Switch, {
                  label: "Enable Auto Start",
                  checked: autoStart ?? false,
                  onChange: (value) => setAutoStart(value),
                }),
              ]),
              h("div", { class: "mt-2" }, [
                h(Switch, {
                  label: "Enable Auto Update",
                  checked: autoUpdate ?? false,
                  onChange: (value) => setAutoUpdate(value),
                }),
              ]),
              h("div", { class: "mt-2" }, [
                h(
                  "button",
                  {
                    onClick: handleCheckForUpdates,
                    disabled: updating,
                    class:
                      "bg-blue-600 hover:bg-blue-700 text-white font-bold py-2 px-4 rounded disabled:opacity-50 disabled:cursor-not-allowed",
                  },
                  "Check for Updates",
                ),
              ]),
              h("div", { class: "mt-2" }, [
                h(ShortcutSetting, {
                  label: "Hot-key",
                  value: hotKey ?? "Alt+space",
                  setValue: setHotKey,
                }),
              ]),
            ]),
          ]),

          h("div", { class: "w-full mt-6" }, [
            h(
              "h2",
              { class: "text-lg font-semibold mb-4 border-b pb-2" },
              "Realtime Translation",
            ),
            h("div", { class: "space-y-4" }, [
              h("div", { class: "mt-2" }, [
                h(Select, {
                  label: "Language",
                  value: realtimeTranslationLanguage ?? "en-US",
                  onChange: (e: KeyboardEvent) =>
                    setRealtimeTranslationLanguage(
                      (e.target as HTMLSelectElement).value,
                    ),
                  options: [
                    { value: "en-US", label: "English (US)" },
                    { value: "ja-JP", label: "Japanese (JP)" },
                  ],
                }),
              ]),
              h("div", { class: "mt-2" }, [
                h(Switch, {
                  label: "Show Overlay",
                  checked: realtimeTranslationOverlay ?? true,
                  onChange: (value) => setRealtimeTranslationOverlay(value),
                }),
              ]),
              h("div", { class: "mt-2" }, [
                h(Select, {
                  label: "Overlay Font Size",
                  value: realtimeTranslationFontSize ?? "16",
                  onChange: (e: KeyboardEvent) =>
                    setRealtimeTranslationFontSize(
                      (e.target as HTMLSelectElement).value,
                    ),
                  options: [
                    { value: "14", label: "Small" },
                    { value: "16", label: "Medium" },
                    { value: "20", label: "Large" },
                    { value: "24", label: "Extra Large" },
                  ],
                }),
              ]),
            ]),
          ]),

          voiceInputShortcut === null
            ? null
            : h("div", { class: "w-full mt-6" }, [
                h(
                  "h2",
                  { class: "text-lg font-semibold mb-4 border-b pb-2" },
                  "Voice Input",
                ),
                h("div", { class: "space-y-4" }, [
                  h("div", { class: "mt-2" }, [
                    h(ShortcutSetting, {
                      label: "Shortcut",
                      value: voiceInputShortcut ?? "Alt+Shift+space",
                      setValue: setVoiceInputShortcut,
                    }),
                  ]),
                  h("div", { class: "mt-2" }, [
                    h(Select, {
                      label: "Model",
                      value: voiceInputModel ?? "base",
                      onChange: (e: KeyboardEvent) => {
                        const value = (e.target as HTMLSelectElement).value;
                        setVoiceInputModel(value);
                        if (value === "kotoba-whisper-v2.0") {
                          setVoiceInputLanguage("ja");
                        }
                      },
                      options: [
                        { value: "tiny", label: "Tiny (75 MB)" },
                        { value: "tiny.en", label: "Tiny English (75 MB)" },
                        { value: "base", label: "Base (142 MB)" },
                        { value: "base.en", label: "Base English (142 MB)" },
                        { value: "small", label: "Small (466 MB)" },
                        { value: "small.en", label: "Small English (466 MB)" },
                        { value: "medium", label: "Medium (1.5 GB)" },
                        {
                          value: "medium.en",
                          label: "Medium English (1.5 GB)",
                        },
                        { value: "large-v1", label: "Large v1 (2.9 GB)" },
                        { value: "large-v2", label: "Large v2 (2.9 GB)" },
                        { value: "large-v3", label: "Large v3 (2.9 GB)" },
                        {
                          value: "large-v3-turbo",
                          label: "Large v3 Turbo (1.5 GB)",
                        },
                        {
                          value: "kotoba-whisper-v2.0",
                          label: "Kotoba Whisper v2.0 (Japanese, 1.5 GB)",
                        },
                        {
                          value: "kotoba-whisper-bilingual-v1.0",
                          label:
                            "Kotoba Whisper Bilingual v1.0 (JA/EN, 1.5 GB)",
                        },
                      ],
                    }),
                  ]),
                  h("div", { class: "mt-2" }, [
                    h(Select, {
                      label: "Language",
                      value: voiceInputLanguage ?? "auto",
                      onChange: (e: KeyboardEvent) =>
                        setVoiceInputLanguage(
                          (e.target as HTMLSelectElement).value,
                        ),
                      options: [
                        { value: "auto", label: "Auto" },
                        { value: "en", label: "English" },
                        { value: "ja", label: "Japanese" },
                        { value: "zh", label: "Chinese" },
                        { value: "ko", label: "Korean" },
                        { value: "de", label: "German" },
                        { value: "fr", label: "French" },
                        { value: "es", label: "Spanish" },
                      ],
                    }),
                  ]),
                  h("div", { class: "mt-2" }, [
                    h(Input, {
                      label: "Prompt",
                      value: voiceInputPrompt ?? "",
                      setValue: setVoiceInputPrompt,
                    }),
                  ]),
                  voiceInputRewrite === null
                    ? null
                    : h("div", { class: "mt-2" }, [
                        h(Switch, {
                          label: "Enable Rewrite",
                          checked: voiceInputRewrite,
                          onChange: (value) => setVoiceInputRewrite(value),
                        }),
                      ]),
                  voiceInputRewrite
                    ? h("div", { class: "mt-2 flex items-center space-x-4" }, [
                        rewriteModelDownloaded
                          ? h(
                              "span",
                              { class: "text-green-800 font-medium" },
                              "Rewrite model downloaded",
                            )
                          : rewriteDownloading
                            ? [
                                h("div", { class: "flex-1" }, [
                                  h(
                                    "div",
                                    {
                                      class:
                                        "w-full bg-gray-200 rounded-full h-4",
                                    },
                                    [
                                      h("div", {
                                        class:
                                          "bg-blue-600 h-4 rounded-full transition-all",
                                        style: {
                                          width: `${Math.round(rewriteDownloadProgress * 100)}%`,
                                        },
                                      }),
                                    ],
                                  ),
                                  h(
                                    "span",
                                    { class: "text-sm text-gray-600 mt-1" },
                                    `${Math.round(rewriteDownloadProgress * 100)}%`,
                                  ),
                                ]),
                                h(
                                  "button",
                                  {
                                    onClick: handleCancelDownloadRewriteModel,
                                    class:
                                      "bg-red-600 hover:bg-red-700 text-white font-bold py-2 px-4 rounded",
                                  },
                                  "Cancel",
                                ),
                              ]
                            : h(
                                "button",
                                {
                                  onClick: handleDownloadRewriteModel,
                                  class:
                                    "bg-blue-600 hover:bg-blue-700 text-white font-bold py-2 px-4 rounded",
                                },
                                "Download Rewrite Model",
                              ),
                      ])
                    : null,
                  h("div", { class: "mt-2" }, [
                    h(Select, {
                      label: "Device",
                      value: voiceInputDevice ?? "Default",
                      onChange: (e: KeyboardEvent) =>
                        setVoiceInputDevice(
                          (e.target as HTMLSelectElement).value,
                        ),
                      options: [
                        { value: "Default", label: "Default" },
                        ...audioDevices.map((d) => ({ value: d, label: d })),
                      ],
                    }),
                  ]),
                  h("div", { class: "mt-2 flex items-center space-x-4" }, [
                    modelDownloaded
                      ? h(
                          "span",
                          { class: "text-green-800 font-medium" },
                          "Model downloaded",
                        )
                      : downloading
                        ? [
                            h("div", { class: "flex-1" }, [
                              h(
                                "div",
                                {
                                  class: "w-full bg-gray-200 rounded-full h-4",
                                },
                                [
                                  h("div", {
                                    class:
                                      "bg-blue-600 h-4 rounded-full transition-all",
                                    style: {
                                      width: `${Math.round(downloadProgress * 100)}%`,
                                    },
                                  }),
                                ],
                              ),
                              h(
                                "span",
                                { class: "text-sm text-gray-600 mt-1" },
                                `${Math.round(downloadProgress * 100)}%`,
                              ),
                            ]),
                            h(
                              "button",
                              {
                                onClick: handleCancelDownloadModel,
                                class:
                                  "bg-red-600 hover:bg-red-700 text-white font-bold py-2 px-4 rounded",
                              },
                              "Cancel",
                            ),
                          ]
                        : h(
                            "button",
                            {
                              onClick: handleDownloadModel,
                              class:
                                "bg-blue-600 hover:bg-blue-700 text-white font-bold py-2 px-4 rounded",
                            },
                            "Download Model",
                          ),
                  ]),
                ]),
              ]),

          h("div", { class: "w-full mt-6" }, [
            h(
              "h2",
              { class: "text-lg font-semibold mb-4 border-b pb-2" },
              "tmux Monitor",
            ),
            h("div", { class: "space-y-4" }, [
              h("div", { class: "mt-2" }, [
                h(Switch, {
                  label: "Show Silence Overlay",
                  checked: tmuxMonitorEnabled ?? false,
                  onChange: (value) => setTmuxMonitorEnabled(value),
                }),
              ]),
              h("div", { class: "mt-2" }, [
                h(Input, {
                  label: "Filter",
                  value: tmuxMonitorFilter ?? "",
                  setValue: setTmuxMonitorFilter,
                }),
              ]),
            ]),
          ]),

          h("div", { class: "w-full mt-6" }, [
            h(
              "h2",
              { class: "text-lg font-semibold mb-4 border-b pb-2" },
              "Spotify",
            ),
            h("div", { class: "space-y-4" }, [
              h("div", { class: "mt-2" }, [
                h(Switch, {
                  label: "Show Currently Playing Overlay",
                  checked: spotifyEnabled ?? false,
                  onChange: (value) => setSpotifyEnabled(value),
                }),
              ]),
            ]),
          ]),
        ],
      ),

      h("div", { class: "flex space-x-4 mt-6", ...dragHandlers }, [
        h(
          "button",
          {
            onClick: handleResetWindowPositions,
            class:
              "bg-blue-600 hover:bg-blue-700 text-white font-bold py-2 px-4 rounded",
          },
          "Reset Window Positions",
        ),
        h(
          "button",
          {
            onClick: async () => {
              if (
                await confirm(
                  "Are you sure you want to reset to default settings?",
                )
              ) {
                setAutoStart(false);
                setAutoUpdate(false);
                setHotKey("Alt+space");
                setRealtimeTranslationLanguage((await locale()) ?? "en-US");
                setRealtimeTranslationOverlay(true);
                setRealtimeTranslationFontSize("16");
                if (voiceInputShortcut !== null)
                  setVoiceInputShortcut("Alt+Shift+space");
                if (voiceInputModel !== null) setVoiceInputModel("base");
                if (voiceInputLanguage !== null) setVoiceInputLanguage("auto");
                if (voiceInputPrompt !== null) setVoiceInputPrompt("");
                if (voiceInputRewrite !== null) setVoiceInputRewrite(false);
                if (voiceInputDevice !== null) setVoiceInputDevice("Default");
                setTmuxMonitorEnabled(false);
                setTmuxMonitorFilter("");
                setSpotifyEnabled(false);
              }
            },
            class:
              "bg-red-600 hover:bg-red-700 text-white font-bold py-2 px-4 rounded",
          },
          "Reset to default",
        ),
      ]),
    ],
  );
};

export default Settings;
