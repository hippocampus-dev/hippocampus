document.addEventListener("DOMContentLoaded", async () => {
  const reloadButton = document.getElementById("reload-extension");

  reloadButton.addEventListener("click", () => {
    chrome.runtime.reload();
  });

  const audioOutputSelect = document.getElementById("audio-output");
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const port = chrome.runtime.connect({ name: "audio-output" });
  port.onMessage.addListener((message) => {
    for (const device of message.devices) {
      audioOutputSelect.add(
        new Option(
          device.label,
          device.deviceId === "default" ? "" : device.label,
          false,
          device.label === message.label,
        ),
      );
    }
  });
  port.postMessage({ type: "audio-output:list", tabId: tab.id });

  audioOutputSelect.addEventListener("change", () => {
    port.postMessage({
      type: "audio-output:select",
      tabId: tab.id,
      label: audioOutputSelect.value === "" ? null : audioOutputSelect.value,
    });
  });
});
