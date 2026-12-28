(() => {
  let sinkId = null;
  const tracked = new WeakSet();
  const references = new Set();
  const registry = new FinalizationRegistry((reference) =>
    references.delete(reference),
  );

  const apply = (target) => {
    // An AudioContext muted by the page reports { type: "none" }: https://webaudio.github.io/web-audio-api/#dom-audiocontext-sinkid
    if (
      sinkId === null ||
      typeof target.sinkId !== "string" ||
      target.sinkId === sinkId
    ) {
      return;
    }
    target.setSinkId(sinkId).catch(console.error);
  };

  const track = (target) => {
    if (!tracked.has(target)) {
      tracked.add(target);
      const reference = new WeakRef(target);
      references.add(reference);
      registry.register(target, reference);
    }
    apply(target);
  };

  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function (...parameters) {
    track(this);
    return play.apply(this, parameters);
  };
  document.addEventListener("play", (event) => track(event.target), true);

  window.AudioContext = class extends AudioContext {
    constructor(...parameters) {
      super(...parameters);
      track(this);
    }
  };

  document.addEventListener("hippocampus:audio-output", async (event) => {
    const devices = await navigator.mediaDevices.enumerateDevices();
    sinkId =
      devices.find(
        (device) =>
          device.kind === "audiooutput" && device.label === event.detail,
      )?.deviceId ?? "";
    for (const element of document.querySelectorAll("audio, video")) {
      track(element);
    }
    for (const reference of references) {
      const target = reference.deref();
      if (target !== undefined) {
        apply(target);
      }
    }
  });
})();
