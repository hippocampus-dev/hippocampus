import { TEMPLATES } from "./automation/templates.js";
import { update } from "./lib/auto_update.js";
import { cookieFromWebAuthFlow } from "./lib/cookie.js";
import { formatResultCsv, parseCsv } from "./lib/csv.js";
import {
  connectNativeHost,
  NativeMessagingRouter,
} from "./lib/native_messaging.js";
import { Page } from "./lib/page.js";
import { parseSSEStream } from "./lib/sse.js";

fetch("https://kaidotio-hippocampus.pages.dev/extension/manifest.json")
  .then((response) => {
    return response.json();
  })
  .then((json) => {
    if (chrome.runtime.getManifest().version !== json.version) {
      chrome.action.setBadgeBackgroundColor({ color: "red" });
      chrome.action.setBadgeText({ text: "Old" });
    }
  });

const abortControllerMap = new Map();

const replaceAbortController = (key) => {
  const abortController = new AbortController();
  if (
    abortControllerMap[key] !== undefined &&
    !abortControllerMap[key].signal.aborted
  ) {
    abortControllerMap[key].abort();
  }
  abortControllerMap[key] = abortController;
  return abortController;
};

const requestCompletion = async (cookie, systemPrompt, content, signal) => {
  const response = await fetch(
    "https://cortex-api.kaidotio.dev/v1/chat/completions",
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Cookie: cookie.value,
      },
      redirect: "manual",
      body: JSON.stringify({
        messages: [
          {
            role: "system",
            content: systemPrompt,
          },
          {
            role: "user",
            content: content,
          },
        ],
        stream: true,
      }),
      signal: signal,
    },
  );
  return response.body === null ? null : response.body.getReader();
};

const cortexReaderStreamMessageToDialogInTab = async (
  reader,
  tabId,
  abortController,
) => {
  for await (const event of parseSSEStream(reader, abortController)) {
    switch (event.type) {
      case "content":
        await chrome.tabs.sendMessage(tabId, {
          type: "dialog:message",
          content: event.content,
        });
        break;
      case "error":
        await chrome.tabs.sendMessage(tabId, {
          type: "dialog:message",
          content: event.message,
        });
        break;
      case "finish":
        if (event.reason === "length") {
          await chrome.tabs.sendMessage(tabId, {
            type: "dialog:message",
            content: "The maximum number of conversations has been exceeded.",
          });
        } else if (event.reason === "content_filter") {
          await chrome.tabs.sendMessage(tabId, {
            type: "dialog:message",
            content: "Your message contains violent or explicit.",
          });
        }
        return;
    }
  }
};

const cortexReaderStreamMessageToDOMInTab = async (
  reader,
  tabId,
  id,
  abortController,
) => {
  for await (const event of parseSSEStream(reader, abortController)) {
    switch (event.type) {
      case "content":
        await chrome.tabs.sendMessage(tabId, {
          type: "dom:update",
          id: id,
          text: event.content,
        });
        break;
      case "error":
        await chrome.tabs.sendMessage(tabId, {
          type: "dom:error",
          error: event.message,
        });
        return;
      case "finish":
        if (event.reason === "length") {
          await chrome.tabs.sendMessage(tabId, {
            type: "dom:error",
            error: "The maximum number of conversations has been exceeded.",
          });
        } else if (event.reason === "content_filter") {
          await chrome.tabs.sendMessage(tabId, {
            type: "dom:error",
            error: "Your message contains violent or explicit content.",
          });
        }
        return;
    }
  }

  await chrome.tabs.sendMessage(tabId, {
    type: "dom:done",
    id: id,
  });
};

const translationPrompt = (message) => `
Translate the given text according to the following rules.
- **Return proper nouns, URLs, code snippets, blockquotes, and any content already in ${message.language ?? chrome.i18n.getUILanguage()} without translation.**
- **NEVER change the document structure for all languages, including line breaks, URLs, code snippets, blockquotes, etc**.
- Translate into ${message.language ?? chrome.i18n.getUILanguage()}.`;

const DIALOG_TASKS = {
  translate: {
    status: "Translating...",
    systemPrompt: translationPrompt,
  },
  summarize: {
    status: "Summarizing...",
    systemPrompt: () =>
      `Your task is to create a concise running summary of actions and information results in the provided text in ${chrome.i18n.getUILanguage()}, focusing on key and potentially important information to remember.`,
  },
  email: {
    status: "Email creating...",
    includeOriginal: true,
    systemPrompt: () =>
      `Your task is to create an email body from the following text in ${chrome.i18n.getUILanguage()}.`,
  },
  respond: {
    status: "Responding...",
    systemPrompt: () =>
      `Your task is to create an email response to the following text in ${chrome.i18n.getUILanguage()}.`,
  },
  suggest: {
    status: "Suggesting...",
    systemPrompt: () =>
      `Your task is to suggest a resolution to the following text in ${chrome.i18n.getUILanguage()}.`,
  },
};

const handleMessage = (message) => {
  return chrome.tabs
    .query({
      active: true,
      currentWindow: true,
    })
    .then(async (tabs) => {
      if (tabs[0].url?.startsWith("chrome://")) {
        return;
      }
      switch (message.type) {
        case "abort": {
          const abortController = abortControllerMap[message.content];
          if (
            abortController !== undefined &&
            !abortController.signal.aborted
          ) {
            abortController.abort();
          }
          return;
        }
        case "styler": {
          return chrome.scripting.insertCSS({
            target: { tabId: tabs[0].id, allFrames: true },
            css: message.css,
            files: message.files,
          });
        }
        case "translate-dom": {
          const cookie = await cookieFromWebAuthFlow(tabs[0].id);
          const abortController = replaceAbortController("dom:update");

          const MAX_CONCURRENT_TRANSLATIONS = 10;

          const processNode = async (node) => {
            if (abortController.signal.aborted) {
              return;
            }

            const reader = await requestCompletion(
              cookie,
              translationPrompt(message),
              node.text,
              abortController.signal,
            );
            if (reader === null) {
              return;
            }
            await cortexReaderStreamMessageToDOMInTab(
              reader,
              tabs[0].id,
              node.id,
              abortController,
            );
          };

          const queue = [...message.nodes];
          const inProgress = new Set();

          while (queue.length > 0 || inProgress.size > 0) {
            if (abortController.signal.aborted) {
              break;
            }

            while (
              queue.length > 0 &&
              inProgress.size < MAX_CONCURRENT_TRANSLATIONS
            ) {
              const node = queue.shift();
              const promise = processNode(node).then(() => {
                inProgress.delete(promise);
              });
              inProgress.add(promise);
            }

            if (inProgress.size > 0) {
              await Promise.race(inProgress);
            }
          }

          await chrome.tabs.sendMessage(tabs[0].id, {
            type: "dom:complete",
          });

          return;
        }
        case "autofill": {
          const cookie = await cookieFromWebAuthFlow(tabs[0].id);
          const abortController = replaceAbortController("dialog:message");

          await chrome.tabs.sendMessage(tabs[0].id, {
            type: "dialog:create",
            content: "Autofilling...",
          });

          const systemPrompt = (entry) => {
            switch (entry.type) {
              case "Multiple choice":
                return `
Your task is to select one of the following options according to the user input.
MUST respond the selected option exactly without any modifications.

Available options:
${entry.options.map((option) => `- ${option}`).join("\n")}
`;
              case "Checkboxes":
              case "Dropdown":
                return `
Your task is to select one or more of the following options according to the user input.
MUST respond comma-separated the selected options exactly without any modifications.

Available options:
${entry.options.map((option) => `- ${option}`).join("\n")}
`;
              default:
                return `Your task is to fill ${entry.type} entry according to the user input in ${chrome.i18n.getUILanguage()}.`;
            }
          };

          const tasks = message.content.entries.map(async (entry) => {
            const response = await fetch(
              "https://cortex-api.kaidotio.dev/v1/chat/completions",
              {
                method: "POST",
                headers: {
                  "Content-Type": "application/json",
                  Cookie: cookie.value,
                },
                redirect: "manual",
                body: JSON.stringify({
                  messages: [
                    {
                      role: "system",
                      content: systemPrompt(entry),
                    },
                    {
                      role: "user",
                      content: entry.name,
                    },
                  ],
                }),
                signal: abortController.signal,
              },
            );
            const json = await response.json();
            if (json.error !== undefined) {
              throw new Error(json.error);
            }
            if (json.choices?.length !== 1) {
              return;
            }

            const choice = json.choices[0];

            const result = choice.message.content;
            await chrome.tabs.sendMessage(tabs[0].id, {
              type: "dialog:message",
              content: `${entry.name}: ${result}\n\n`,
            });
            switch (entry.type) {
              case "Multiple choice":
              case "Checkboxes":
              case "Dropdown":
                return result
                  .split(",")
                  .map((option) => option.trim())
                  .map((option) => {
                    return `entry.${entry.id}=${encodeURIComponent(option)}`;
                  });
              default:
                return `entry.${entry.id}=${encodeURIComponent(result)}`;
            }
          });
          const prefill = await Promise.all(tasks)
            .then((results) => {
              return results.flat();
            })
            .catch(async (error) => {
              await chrome.tabs.sendMessage(tabs[0].id, {
                type: "dialog:message",
                content: error,
              });
              return [];
            });
          if (prefill.length > 0) {
            const url = `${message.content.url}?${prefill.join("&")}`.replace(
              "/formResponse",
              "/viewform",
            );
            return chrome.tabs.sendMessage(tabs[0].id, {
              type: "dialog:message",
              // encodeURIComponent leaves parentheses, and an unpaired one in an answer would end the Markdown link
              content: `[Autofilled URL](${url.replace(/[()]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`)})`,
            });
          }
          return;
        }
        default: {
          const task = DIALOG_TASKS[message.type];
          if (task === undefined) {
            return;
          }
          const cookie = await cookieFromWebAuthFlow(tabs[0].id);
          const abortController = replaceAbortController("dialog:message");

          await chrome.tabs.sendMessage(tabs[0].id, {
            type: "dialog:create",
            content: task.status,
            original: task.includeOriginal ? message : undefined,
          });

          const reader = await requestCompletion(
            cookie,
            task.systemPrompt(message),
            message.content,
            abortController.signal,
          );
          if (reader === null) {
            return;
          }
          return cortexReaderStreamMessageToDialogInTab(
            reader,
            tabs[0].id,
            abortController,
          );
        }
      }
    });
};

chrome.runtime.onMessage.addListener(handleMessage);

chrome.contextMenus.onClicked.addListener(async (message, tab) => {
  if (tab.url?.startsWith("chrome://")) {
    return;
  }
  if (message.menuItemId.startsWith("translate-dom:")) {
    const language = message.menuItemId.replace("translate-dom:", "");
    await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: (language) => {
        if (typeof domProcessor === "function") {
          const p = domProcessor((nodes) => {
            chrome.runtime.sendMessage({
              type: "translate-dom",
              nodes: nodes,
              language: language,
            });
          });
          p(document.body);
        }
      },
      args: [language],
    });
  } else if (message.menuItemId.startsWith("translate-dom-with-original:")) {
    const language = message.menuItemId.replace(
      "translate-dom-with-original:",
      "",
    );
    await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: (language) => {
        if (typeof domProcessor === "function") {
          const p = domProcessor(
            (nodes) => {
              chrome.runtime.sendMessage({
                type: "translate-dom",
                nodes: nodes,
                language: language,
              });
            },
            { keepOriginal: true },
          );
          p(document.body);
        }
      },
      args: [language],
    });
  } else if (message.menuItemId === "chat") {
    chrome.sidePanel.open({ tabId: tab.id });
  } else {
    return handleMessage({
      type: message.menuItemId,
      content: message.selectionText,
    });
  }
});

const parentTabMap = new Map();

chrome.tabs.onCreated.addListener((tab) => {
  if (!tab.openerTabId) return;

  chrome.storage.sync.get(["autoCloseUrlPatterns"], (items) => {
    const urlPatterns = items.autoCloseUrlPatterns || [];

    if (urlPatterns.length === 0) {
      return;
    }

    parentTabMap.set(tab.id, tab.openerTabId);

    chrome.tabs.get(tab.openerTabId, (parentTab) => {
      let shouldAutoClose = false;

      for (const pattern of urlPatterns) {
        if (
          new RegExp(
            `^${pattern.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\\\*/g, ".*")}$`,
          ).test(parentTab.url)
        ) {
          shouldAutoClose = true;
          break;
        }
      }

      if (
        shouldAutoClose &&
        parentTab.url !== tab.pendingUrl &&
        parentTab.url !== tab.url
      ) {
        setTimeout(() => {
          chrome.tabs.get(tab.id, (currentTab) => {
            if (currentTab && !currentTab.active) {
              chrome.tabs.remove(tab.id);
            }
          });
        }, 10);
      }
    });
  });
});

// Output device ids are hashed per origin: https://w3c.github.io/mediacapture-main/#dom-mediadeviceinfo-deviceid
const getAudioOutputSelection = async (tabId) => {
  const key = `audioOutput:${tabId}`;
  const items = await chrome.storage.session.get([key]);
  return items[key] ?? null;
};

// Device enumeration and setSinkId need the microphone permission: https://w3c.github.io/mediacapture-output/#dom-htmlmediaelement-setsinkid
const syncMicrophonePermissions = async (extraOrigins) => {
  const items = await chrome.storage.session.get(null);
  const origins = new Set(extraOrigins);
  for (const [key, selection] of Object.entries(items)) {
    if (key.startsWith("audioOutput:")) {
      origins.add(selection.origin);
    }
  }
  await chrome.contentSettings.microphone.clear({});
  await Promise.all(
    [...origins].map((origin) =>
      chrome.contentSettings.microphone.set({
        primaryPattern: `${origin}/*`,
        setting: "allow",
      }),
    ),
  );
};

const setAudioOutputSelection = async (tabId, selection) => {
  const key = `audioOutput:${tabId}`;
  if (selection === null) {
    await chrome.storage.session.remove(key);
  } else {
    await chrome.storage.session.set({ [key]: selection });
  }
  await syncMicrophonePermissions([]);
};

const applyAudioOutput = (target, label) => {
  return chrome.scripting.executeScript({
    target: target,
    world: "MAIN",
    func: (label) => {
      document.dispatchEvent(
        new CustomEvent("hippocampus:audio-output", { detail: label }),
      );
    },
    args: [label],
  });
};

// chrome.storage.session is cleared on extension reload while extension content settings persist: https://developer.chrome.com/docs/extensions/reference/api/storage
syncMicrophonePermissions([]).catch(console.error);

chrome.tabs.onRemoved.addListener(async (tabId) => {
  parentTabMap.delete(tabId);
  if ((await getAudioOutputSelection(tabId)) !== null) {
    await setAudioOutputSelection(tabId, null);
  }
});

chrome.webNavigation.onDOMContentLoaded.addListener(async (details) => {
  const selection = await getAudioOutputSelection(details.tabId);
  if (
    selection === null ||
    (details.frameType === "outermost_frame" &&
      new URL(details.url).origin !== selection.origin)
  ) {
    return;
  }
  await applyAudioOutput(
    { tabId: details.tabId, documentIds: [details.documentId] },
    selection.label,
  );
});

// Prerendered and back/forward cached pages become active through onCommitted without onDOMContentLoaded: https://developer.chrome.com/blog/extension-instantnav
chrome.webNavigation.onCommitted.addListener(async (details) => {
  if (
    details.frameType !== "outermost_frame" ||
    details.documentLifecycle !== "active"
  ) {
    return;
  }
  const selection = await getAudioOutputSelection(details.tabId);
  if (selection === null) {
    return;
  }
  if (new URL(details.url).origin !== selection.origin) {
    await setAudioOutputSelection(details.tabId, null);
    return;
  }
  await applyAudioOutput(
    { tabId: details.tabId, allFrames: true },
    selection.label,
  );
});

chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== "audio-output") {
    return;
  }
  let connected = true;
  port.onDisconnect.addListener(() => {
    connected = false;
  });
  port.onMessage.addListener(async (message) => {
    const tab = await chrome.tabs.get(message.tabId);
    const url = new URL(tab.url);
    switch (message.type) {
      case "audio-output:list": {
        let devices = [];
        // Extension content setting patterns accept only http, https and file without a path wildcard: https://developer.chrome.com/docs/extensions/reference/api/contentSettings#content-setting-patterns
        if (url.protocol === "http:" || url.protocol === "https:") {
          await syncMicrophonePermissions([url.origin]);
          try {
            const [injection] = await chrome.scripting.executeScript({
              target: { tabId: tab.id },
              injectImmediately: true,
              func: async () => {
                // Undefined outside secure contexts: https://w3c.github.io/mediacapture-main/#dom-navigator-mediadevices
                if (navigator.mediaDevices === undefined) {
                  return [];
                }
                const devices = await navigator.mediaDevices.enumerateDevices();
                return devices
                  .filter((device) => device.kind === "audiooutput")
                  .map((device) => ({
                    deviceId: device.deviceId,
                    label: device.label,
                  }));
              },
            });
            devices = injection.result;
          } finally {
            await syncMicrophonePermissions([]);
          }
        }
        if (connected) {
          port.postMessage({
            devices: devices,
            label: (await getAudioOutputSelection(tab.id))?.label ?? null,
          });
        }
        return;
      }
      case "audio-output:select": {
        await setAudioOutputSelection(
          tab.id,
          message.label === null
            ? null
            : { label: message.label, origin: url.origin },
        );
        await applyAudioOutput(
          { tabId: tab.id, allFrames: true },
          message.label,
        );
        return;
      }
    }
  });
});

// Shorter than the 30 second idle timeout: https://developer.chrome.com/docs/extensions/develop/concepts/service-workers/lifecycle
const AUTOMATION_KEEPALIVE_INTERVAL = 20000;

const setAutomationEnvironment = async (active) => {
  if (active) {
    chrome.power.requestKeepAwake("system");
  } else {
    chrome.power.releaseKeepAwake();
  }
  const results = await Promise.allSettled([
    ...[
      chrome.contentSettings.automaticDownloads,
      chrome.contentSettings.popups,
    ].map((setting) =>
      active
        ? setting.set({ primaryPattern: "<all_urls>", setting: "allow" })
        : setting.clear({}),
    ),
    active
      ? chrome.downloads.setUiOptions({ enabled: false })
      : chrome.downloads.setUiOptions({ enabled: true }).catch(() => {}), // https://developer.chrome.com/docs/extensions/reference/api/downloads#method-setUiOptions
  ]);
  const failure = results.find((result) => result.status === "rejected");
  if (failure !== undefined) {
    throw failure.reason;
  }
};

// Chrome reloads extension content settings from prefs at startup and on re-enable: https://source.chromium.org/chromium/chromium/src/+/main:extensions/browser/api/content_settings/content_settings_service.cc
let automationEnvironment = setAutomationEnvironment(false).catch(
  console.error,
);
const activeAutomations = new Set();

const updateAutomationEnvironment = (update) => {
  const updated = automationEnvironment.then(update);
  automationEnvironment = updated.catch(console.error);
  return updated;
};

const executeAutomation = async (
  template,
  { fileName, header, records, concurrency, timeout, signal, onChange },
) => {
  const owner = {};
  await updateAutomationEnvironment(async () => {
    if (activeAutomations.size === 0) {
      try {
        await setAutomationEnvironment(true);
      } catch (error) {
        await setAutomationEnvironment(false).catch(console.error);
        throw error;
      }
    }
    activeAutomations.add(owner);
  });

  const results = records.map(() => ({
    status: "pending",
    values: {},
    error: "",
  }));
  const cancellation = new Promise((_, reject) => {
    signal.addEventListener("abort", () => reject(new Error("cancelled")));
  });
  cancellation.catch(() => {});
  let error;

  const withPage = async (focused, timeout, callback) => {
    let windowId = null;
    try {
      const window = await chrome.windows.create({
        url: "about:blank",
        focused,
      });
      windowId = window.id;
      if (signal.aborted) {
        throw new Error("cancelled");
      }
      const tabId = window.tabs[0].id;
      await chrome.debugger.attach({ tabId }, "1.3");
      await chrome.debugger.sendCommand({ tabId }, "Page.enable", {});
      await chrome.debugger.sendCommand({ tabId }, "Network.enable", {});
      return await Promise.race([
        callback(new Page(tabId, Date.now() + timeout)),
        cancellation,
      ]);
    } finally {
      if (windowId !== null) {
        // The user may have closed the window during the run
        await chrome.windows.remove(windowId).catch(() => {});
      }
    }
  };

  // Hooks may wait for the user to sign in
  const runHook = async (name, ...parameters) => {
    if (template[name] === undefined || signal.aborted) {
      return true;
    }
    try {
      await withPage(true, Number.POSITIVE_INFINITY, (page) =>
        template[name](page, ...parameters),
      );
      return true;
    } catch (failure) {
      error = `${name} failed: ${signal.aborted ? "cancelled" : failure.message}`;
      return false;
    }
  };

  if (await runHook("beforeAll")) {
    let next = 0;
    await Promise.all(
      Array.from(
        { length: Math.min(concurrency, records.length) },
        async () => {
          while (!signal.aborted && next < records.length) {
            const index = next++;
            const record = records[index];
            const result = results[index];
            result.status = "running";
            onChange(index, result);

            try {
              result.values =
                (await withPage(false, timeout, (page) =>
                  template.run(page, record),
                )) ?? {};
              result.status = "done";
            } catch (failure) {
              result.status = "failed";
              result.error = signal.aborted ? "cancelled" : failure.message;
            }
            onChange(index, result);
          }
        },
      ),
    );
  }
  await runHook("afterAll", {
    fileName,
    records,
    results,
    csv: formatResultCsv(header, template.resultColumns, records, results),
  });

  await updateAutomationEnvironment(async () => {
    if (activeAutomations.delete(owner) && activeAutomations.size === 0) {
      await setAutomationEnvironment(false);
    }
  }).catch((failure) => {
    error ??= failure.message;
  });
  return { results, error };
};

const nativeMessagingRouter = new NativeMessagingRouter()
  .register("ping", () => ({ pong: true }))
  .register("open_automation", async (message) => {
    const parameters = new URLSearchParams();
    if (typeof message.template === "string" && message.template !== "") {
      if (!TEMPLATES.some((template) => template.id === message.template)) {
        throw new Error(`unknown template: ${message.template}`);
      }
      parameters.set("template", message.template);
    }
    if (typeof message.csv === "string") {
      // automation.js treats an empty fileName as no CSV loaded
      if (typeof message.fileName !== "string" || message.fileName === "") {
        throw new Error("fileName is required with csv");
      }
      const key = `automationCsv:${crypto.randomUUID()}`;
      await chrome.storage.session.set({
        [key]: { fileName: message.fileName, csv: message.csv },
      });
      parameters.set("csv", key);
    }
    const tab = await chrome.tabs.create({
      url: chrome.runtime.getURL(`automation.html?${parameters}`),
    });
    await chrome.windows.update(tab.windowId, { focused: true });
  })
  // The native messaging port keeps this service worker alive during the run: https://developer.chrome.com/docs/extensions/develop/concepts/service-workers/lifecycle#chrome_105
  .register("execute_automation", async (message, signal) => {
    const template = TEMPLATES.find(
      (template) => template.id === message.template,
    );
    if (template === undefined) {
      throw new Error(`unknown template: ${message.template}`);
    }
    if (typeof message.csv !== "string") {
      throw new Error("csv is required");
    }
    if (typeof message.fileName !== "string" || message.fileName === "") {
      throw new Error("fileName is required");
    }
    const { header, records } = parseCsv(message.csv);
    const missing = template.columns.filter((name) => !header.includes(name));
    if (missing.length > 0) {
      throw new Error(`CSV header must include: ${missing.join(", ")}`);
    }
    const { results, error } = await executeAutomation(template, {
      fileName: message.fileName,
      header,
      records,
      concurrency: Math.max(1, Number(message.concurrency ?? 4)),
      timeout: Math.max(
        1,
        Number(message.timeout ?? template.timeout ?? Number.POSITIVE_INFINITY),
      ),
      signal,
      onChange: () => {},
    });
    return {
      results,
      csv: formatResultCsv(header, template.resultColumns, records, results),
      error: error ?? null,
    };
  });
const nativeMessaging = connectNativeHost(nativeMessagingRouter);

// The listener starts this service worker whenever Chrome loads or re-enables the extension: https://developer.chrome.com/docs/extensions/reference/api/runtime#event-onExtensionLoaded
chrome.runtime.onExtensionLoaded.addListener(() => {
  nativeMessaging.reconnect();
});

chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== "automation") {
    return;
  }
  let connected = true;
  // Chrome throttles chained timers in a page hidden for 5 minutes: https://developer.chrome.com/blog/timer-throttling-in-chrome-88
  const keepalive = setInterval(
    chrome.runtime.getPlatformInfo,
    AUTOMATION_KEEPALIVE_INTERVAL,
  );
  const abortController = new AbortController();
  port.onDisconnect.addListener(() => {
    connected = false;
    clearInterval(keepalive);
    abortController.abort();
  });
  port.onMessage.addListener(async (message) => {
    if (message.type === "automation:cancel") {
      abortController.abort();
      return;
    }
    if (message.type !== "automation:run") {
      return;
    }
    const { error } = await executeAutomation(
      TEMPLATES.find((template) => template.id === message.template),
      {
        fileName: message.fileName,
        header: message.header,
        records: message.records,
        concurrency: message.concurrency,
        timeout: message.timeout ?? Number.POSITIVE_INFINITY,
        signal: abortController.signal,
        onChange: (index, result) => {
          if (connected) {
            port.postMessage({ type: "automation:progress", index, result });
          }
        },
      },
    ).catch((failure) => ({ error: failure.message }));
    if (connected) {
      port.postMessage({ type: "automation:done", error });
    }
  });
});

// Same as the Chrome Web Store update check: https://chromium.googlesource.com/chromium/src/+/main/extensions/common/constants.h
const AUTO_UPDATE_INTERVAL_MINUTES = 300;

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "auto-update") {
    update().catch(console.error);
  }
});

chrome.runtime.onStartup.addListener(() => {
  chrome.alarms.create("auto-update", {
    periodInMinutes: AUTO_UPDATE_INTERVAL_MINUTES,
  });
  update().catch(console.error);
});

chrome.runtime.onInstalled.addListener(() => {
  chrome.alarms.create("auto-update", {
    periodInMinutes: AUTO_UPDATE_INTERVAL_MINUTES,
  });
  update().catch(console.error);
  chrome.contextMenus.create({
    id: "translate",
    title: "Translate",
    contexts: ["selection"],
  });
  chrome.contextMenus.create({
    id: "summarize",
    title: "Summarize",
    contexts: ["selection"],
  });
  chrome.contextMenus.create({
    id: "chat",
    title: "Chat",
  });
  chrome.contextMenus.create({
    id: "translate-dom",
    title: "Translate DOM",
  });
  [
    { id: "ja", name: "Japanese" },
    { id: "en", name: "English" },
  ].forEach((language) => {
    chrome.contextMenus.create({
      parentId: "translate-dom",
      id: `translate-dom:${language.id}`,
      title: language.name,
    });
  });
  chrome.contextMenus.create({
    id: "translate-dom-with-original",
    title: "Translate DOM with Original",
  });
  [
    { id: "ja", name: "Japanese" },
    { id: "en", name: "English" },
  ].forEach((language) => {
    chrome.contextMenus.create({
      parentId: "translate-dom-with-original",
      id: `translate-dom-with-original:${language.id}`,
      title: language.name,
    });
  });
});
