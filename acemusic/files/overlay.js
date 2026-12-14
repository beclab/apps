// Olares overlay for ACE Music's own page (injected by nginx before the page's
// own modules, see README). It changes nothing upstream; it only fills in what
// the browser leaves out.
//
// AudioWorklet outside a secure context. ACE's player streams through an
// AudioWorklet (/worklet.js), which browsers expose only over HTTPS or on
// localhost. Opened over plain HTTP from the local network (the app's
// .olares.local address), the page would load but never play. This defines
// audioWorklet.addModule, AudioWorkletProcessor, registerProcessor and
// AudioWorkletNode on the main thread: the processor class from the page's
// own worklet.js runs unchanged inside a ScriptProcessorNode, 128 frames at a
// time, and its port delivers messages asynchronously as a worklet's would.
(() => {
  if (typeof BaseAudioContext === "undefined" || "audioWorklet" in BaseAudioContext.prototype) return;

  const FRAMES = 2048;
  const QUANTUM = 128;
  const processors = new Map();
  let constructing = null;

  class Port {
    constructor() { this.onmessage = null; this.peer = null; }
    postMessage(data) {
      const peer = this.peer;
      queueMicrotask(() => peer.onmessage && peer.onmessage({data}));
    }
  }

  class AudioWorkletProcessor {
    constructor() { this.port = constructing; }
  }

  async function addModule(context, url) {
    const response = await fetch(url);
    if (!response.ok) throw new DOMException(`Cannot load ${url}`, "AbortError");
    const source = await response.text();
    // The worklet global scope offers these names; nothing else is provided.
    new Function("AudioWorkletProcessor", "registerProcessor", "sampleRate", "currentTime", source)(
      AudioWorkletProcessor,
      (name, processor) => processors.set(name, processor),
      context.sampleRate,
      0,
    );
  }

  const worklets = new WeakMap();
  Object.defineProperty(BaseAudioContext.prototype, "audioWorklet", {
    configurable: true,
    get() {
      if (!worklets.has(this)) worklets.set(this, {addModule: (url) => addModule(this, url)});
      return worklets.get(this);
    },
  });

  window.AudioWorkletNode = function AudioWorkletNode(context, name, options = {}) {
    const Processor = processors.get(name);
    if (!Processor) throw new DOMException(`No processor named ${name}`, "InvalidStateError");
    const channels = (options.outputChannelCount && options.outputChannelCount[0]) || 2;
    const node = context.createScriptProcessor(FRAMES, 0, channels);
    const port = new Port();
    const inner = new Port();
    port.peer = inner;
    inner.peer = port;
    constructing = inner;
    let processor;
    try { processor = new Processor(options); } finally { constructing = null; }
    let alive = true;
    node.port = port;
    node.onaudioprocess = ({outputBuffer}) => {
      const outputs = [];
      for (let c = 0; c < outputBuffer.numberOfChannels; c++) outputs.push(outputBuffer.getChannelData(c));
      for (let offset = 0; offset < outputBuffer.length; offset += QUANTUM) {
        const quantum = outputs.map((channel) => {
          const part = channel.subarray(offset, offset + QUANTUM);
          part.fill(0);
          return part;
        });
        if (alive) alive = processor.process([], [quantum], {}) !== false;
      }
    };
    return node;
  };
})();
