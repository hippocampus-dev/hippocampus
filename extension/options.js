import {
  loadDirectoryHandle,
  saveDirectoryHandle,
  update,
} from "./lib/auto_update.js";

const autoUpdateAuthorizationInput = document.getElementById(
  "auto-update-authorization",
);

chrome.storage.local.get(["autoUpdateAuthorization"], (items) => {
  autoUpdateAuthorizationInput.value = items.autoUpdateAuthorization || "";
});

autoUpdateAuthorizationInput.addEventListener("input", () => {
  chrome.storage.local.set({
    autoUpdateAuthorization: autoUpdateAuthorizationInput.value,
  });
});

document
  .getElementById("auto-update-select-directory")
  .addEventListener("click", async () => {
    const handle = await window.showDirectoryPicker({ mode: "readwrite" });
    await saveDirectoryHandle(handle);
    await chrome.storage.local.remove("autoUpdateFiles");
    await update().catch((error) => alert(error.message));
  });

const slackPrefixKeySelect = document.getElementById("slack-prefix-key");
const bindingsContainer = document.getElementById("slack-emoji-bindings");

const saveSlackEmojiMap = () => {
  const emojiMap = {};
  bindingsContainer.querySelectorAll("tr").forEach((bindingRow) => {
    const [keyInput, emojiInput] = bindingRow.querySelectorAll("input");
    if (keyInput.value && emojiInput.value) {
      emojiMap[keyInput.value.toLowerCase()] = emojiInput.value;
    }
  });
  chrome.storage.sync.set({ slackEmojiMap: emojiMap });
};

const appendSlackBinding = (key, emoji) => {
  const bindingRow = bindingsContainer.insertRow();

  const keyInput = document.createElement("input");
  keyInput.type = "text";
  keyInput.value = key;
  keyInput.maxLength = 1;
  keyInput.size = 1;
  keyInput.setAttribute("aria-label", "Key");

  const emojiInput = document.createElement("input");
  emojiInput.type = "text";
  emojiInput.value = emoji;
  emojiInput.placeholder = "emoji name (e.g., thumbsup)";
  emojiInput.setAttribute("aria-label", "Emoji Name");

  const removeButton = document.createElement("button");
  removeButton.type = "button";
  removeButton.textContent = "Remove";
  removeButton.onclick = () => {
    bindingRow.remove();
    saveSlackEmojiMap();
  };

  bindingRow.insertCell().appendChild(keyInput);
  bindingRow.insertCell().appendChild(emojiInput);
  bindingRow.insertCell().appendChild(removeButton);
};

slackPrefixKeySelect.addEventListener("change", () => {
  chrome.storage.sync.set({ slackPrefixKey: slackPrefixKeySelect.value });
});
bindingsContainer.addEventListener("change", saveSlackEmojiMap);
document
  .getElementById("slack-add-binding")
  .addEventListener("click", () => appendSlackBinding("", ""));

chrome.storage.sync.get(
  [
    "slackPrefixKey",
    "slackEmojiMap",
    "blockedChannels",
    "autoCloseUrlPatterns",
  ],
  (items) => {
    slackPrefixKeySelect.value = items.slackPrefixKey || "ctrl";

    Object.entries(items.slackEmojiMap || {}).forEach(([key, emoji]) =>
      appendSlackBinding(key, emoji),
    );

    const blockedChannels = items.blockedChannels || [];
    const youtubeContainer = document.getElementById(
      "youtube-blocked-channels",
    );

    blockedChannels.forEach((channel) => {
      const channelItem = document.createElement("li");
      channelItem.textContent = `${channel} `;

      const unblockButton = document.createElement("button");
      unblockButton.type = "button";
      unblockButton.textContent = "Unblock";
      unblockButton.onclick = () => {
        chrome.storage.sync.get(["blockedChannels"], (items) => {
          const channels = items.blockedChannels || [];
          const updatedChannels = channels.filter((c) => c !== channel);
          chrome.storage.sync.set({ blockedChannels: updatedChannels }, () => {
            channelItem.remove();
          });
        });
      };

      channelItem.appendChild(unblockButton);
      youtubeContainer.appendChild(channelItem);
    });

    if (blockedChannels.length === 0) {
      const emptyItem = document.createElement("li");
      emptyItem.textContent = "No blocked channels";
      youtubeContainer.appendChild(emptyItem);
    }

    const urlPatterns = items.autoCloseUrlPatterns || [];
    const urlPatternsContainer = document.getElementById("url-patterns-list");

    const renderUrlPatterns = () => {
      urlPatternsContainer.innerHTML = "";

      if (urlPatterns.length === 0) {
        const emptyItem = document.createElement("li");
        emptyItem.textContent = "No URL patterns configured";
        urlPatternsContainer.appendChild(emptyItem);
      } else {
        urlPatterns.forEach((pattern) => {
          const patternItem = document.createElement("li");

          const patternCode = document.createElement("code");
          patternCode.textContent = pattern;

          const removeButton = document.createElement("button");
          removeButton.type = "button";
          removeButton.textContent = "Remove";
          removeButton.onclick = () => {
            const index = urlPatterns.indexOf(pattern);
            if (index > -1) {
              urlPatterns.splice(index, 1);
              renderUrlPatterns();
              chrome.storage.sync.set({ autoCloseUrlPatterns: urlPatterns });
            }
          };

          patternItem.append(patternCode, " ", removeButton);
          urlPatternsContainer.appendChild(patternItem);
        });
      }
    };

    renderUrlPatterns();

    document
      .getElementById("url-pattern-form")
      .addEventListener("submit", (event) => {
        event.preventDefault();
        const input = document.getElementById("new-url-pattern");
        const pattern = input.value.trim();

        if (pattern && !urlPatterns.includes(pattern)) {
          urlPatterns.push(pattern);
          input.value = "";
          renderUrlPatterns();
          chrome.storage.sync.set({ autoCloseUrlPatterns: urlPatterns });
        }
      });
  },
);

const directoryHandle = await loadDirectoryHandle();
const grantPermissionButton = document.getElementById(
  "auto-update-grant-permission",
);
// "Allow on every visit" is offered only when requestPermission() restores a revoked grant: https://developer.chrome.com/blog/persistent-permissions-for-the-file-system-access-api
if (
  directoryHandle !== undefined &&
  (await directoryHandle.queryPermission({ mode: "readwrite" })) !== "granted"
) {
  grantPermissionButton.hidden = false;
}
grantPermissionButton.addEventListener("click", async () => {
  const handle = await loadDirectoryHandle();
  if ((await handle.requestPermission({ mode: "readwrite" })) === "granted") {
    grantPermissionButton.hidden = true;
  }
  await update().catch((error) => alert(error.message));
});
