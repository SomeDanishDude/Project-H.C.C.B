// Frame worker — M3.5 walking skeleton.
// Receives transferred RGBA buffers, proves the transport works, returns a
// rectangle for the overlay. ZERO DECODING lives here yet; the decode loop
// (port of core-py's pipeline) arrives at M6.

import type { FrameMessage, StatsMessage, Rect } from "./types";

const ctx = self as unknown as DedicatedWorkerGlobalScope;

const DARK_LUMA = 80;
const SAMPLE_STRIDE = 2; // look at every 2nd pixel in both axes — plenty for a bbox

let lastFrameAt = 0;
let smoothedFps = 0;

function analyze(msg: FrameMessage): StatsMessage {
  const t0 = performance.now();
  const px = new Uint8ClampedArray(msg.buffer);
  const { width, height } = msg;

  let lumaSum = 0;
  let samples = 0;
  let darkCount = 0;
  let minX = width, minY = height, maxX = -1, maxY = -1;

  for (let y = 0; y < height; y += SAMPLE_STRIDE) {
    let i = y * width * 4;
    for (let x = 0; x < width; x += SAMPLE_STRIDE, i += 4 * SAMPLE_STRIDE) {
      const luma = (px[i] + px[i + 1] + px[i + 2]) / 3;
      lumaSum += luma;
      samples++;
      if (luma < DARK_LUMA) {
        darkCount++;
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
      }
    }
  }

  // Require a token amount of dark content before claiming a rectangle.
  const darkRect: Rect | null =
    darkCount >= 25 ? { x: minX, y: minY, w: maxX - minX + 1, h: maxY - minY + 1 } : null;

  const now = performance.now();
  if (lastFrameAt > 0) {
    const inst = 1000 / Math.max(1, now - lastFrameAt);
    smoothedFps = smoothedFps === 0 ? inst : smoothedFps * 0.9 + inst * 0.1;
  }
  lastFrameAt = now;

  return {
    type: "stats",
    frameIndex: msg.frameIndex,
    width,
    height,
    meanLuma: Math.round(lumaSum / Math.max(1, samples)),
    darkRect,
    workerMs: Math.round((now - t0) * 10) / 10,
    workerFps: Math.round(smoothedFps * 10) / 10,
  };
}

ctx.onmessage = (ev: MessageEvent<FrameMessage>) => {
  if (ev.data?.type === "frame") {
    ctx.postMessage(analyze(ev.data));
  }
};

ctx.postMessage({ type: "ready" });
