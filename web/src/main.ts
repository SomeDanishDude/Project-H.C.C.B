// M3.5 walking skeleton orchestrator: context checks -> camera (or demo) ->
// hidden capture canvas -> transferred frames -> worker -> overlay rectangle.
// Zero decoding. The platform risks live here, not in the decoder (spec, M3.5).

import { detectContext, type AppContext } from "./context";
import { startCamera, streamAlive, CameraError } from "./camera";
import { drawDemoFrame, DEMO_WIDTH, DEMO_HEIGHT } from "./demo";
import { Overlay } from "./overlay";
import type { FrameMessage, StatsMessage, WorkerOut } from "./types";

const MAX_LONG_EDGE = 1080; // downscale before analysis (spec 8 stage 1)

const video = document.getElementById("video") as HTMLVideoElement;
const overlayCanvas = document.getElementById("overlay") as HTMLCanvasElement;
const stage = document.getElementById("stage") as HTMLElement;
const hud = document.getElementById("hud") as HTMLElement;
const statusbar = document.getElementById("statusbar") as HTMLElement;
const interstitial = document.getElementById("interstitial") as HTMLElement;

const overlay = new Overlay(overlayCanvas, stage);

// Hidden capture canvas — willReadFrequently keeps getImageData off the GPU
// readback slow path (spec 9.3).
const capture = document.createElement("canvas");
const captureCtx = capture.getContext("2d", { willReadFrequently: true })!;

let appCtx: AppContext;
let mode: "camera" | "demo" = "camera";
let worker: Worker | null = null;
let workerReady = false;
let inFlight = false;
let frameIndex = 0;
let lastStats: StatsMessage | null = null;
let mainFps = 0;
let lastCaptureAt = 0;
let hudDirty = true;

function setStatus(html: string): void {
  statusbar.innerHTML = html;
}

// ---------------------------------------------------------------------------
// Interstitials (spec 9.3: in-app browsers block or break getUserMedia)
// ---------------------------------------------------------------------------

function showInterstitial(kind: "inapp" | "insecure" | "unsupported"): void {
  const copyBtn = `<button id="copylink">Copy link</button>`;
  const demoLink = `<p><a href="?demo=1">…or run the camera-free demo</a></p>`;
  let body = "";
  if (kind === "inapp") {
    const name = appCtx.inAppName ?? "an in-app browser";
    const hint = appCtx.ios
      ? "Tap the ⋯ or share menu and choose “Open in Safari”."
      : "Tap the ⋮ menu and choose “Open in browser”.";
    body = `
      <h1>Open in your real browser</h1>
      <p>This page is running inside <strong>${name}</strong>, which blocks
      camera access. ${hint}</p>
      <p>${copyBtn}</p>
      ${demoLink}`;
  } else if (kind === "insecure") {
    body = `
      <h1>HTTPS required</h1>
      <p>Camera access only works on secure (HTTPS) pages — this is a browser
      rule, not ours. Open the HTTPS version of this link.</p>
      ${demoLink}`;
  } else {
    body = `
      <h1>No camera API</h1>
      <p>This browser does not expose <code>getUserMedia</code>.</p>
      ${demoLink}`;
  }
  interstitial.innerHTML = body;
  interstitial.hidden = false;
  document.getElementById("copylink")?.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(location.href);
      setStatus("link copied — paste it into your browser");
    } catch {
      setStatus(`copy this link: ${location.href}`);
    }
  });
}

// ---------------------------------------------------------------------------
// Worker wiring
// ---------------------------------------------------------------------------

function startWorker(): void {
  worker = new Worker(new URL("./worker.ts", import.meta.url), { type: "module" });
  worker.onmessage = (ev: MessageEvent<WorkerOut>) => {
    const msg = ev.data;
    if (msg.type === "ready") {
      workerReady = true;
      // Camera mode owns its status line (acquireCamera may still be waiting
      // on the permission prompt — claiming "scanning" here would be a lie).
      if (mode === "demo") setStatus("demo mode — synthetic frames");
    } else if (msg.type === "stats") {
      inFlight = false;
      lastStats = msg;
      hudDirty = true;
      overlay.draw(msg);
    }
  };
  worker.onerror = (ev) => setStatus(`worker error: ${ev.message}`);
}

function sendFrame(source: CanvasImageSource, srcW: number, srcH: number): void {
  const scale = Math.min(1, MAX_LONG_EDGE / Math.max(srcW, srcH));
  const w = Math.max(1, Math.round(srcW * scale));
  const h = Math.max(1, Math.round(srcH * scale));
  if (capture.width !== w || capture.height !== h) {
    capture.width = w;
    capture.height = h;
  }
  captureCtx.drawImage(source, 0, 0, w, h);
  const imageData = captureCtx.getImageData(0, 0, w, h);
  const msg: FrameMessage = {
    type: "frame",
    buffer: imageData.data.buffer,
    width: w,
    height: h,
    frameIndex: frameIndex++,
    sentAt: performance.now(),
  };
  worker!.postMessage(msg, [msg.buffer]); // TRANSFER, never clone (spec 9.3)
  inFlight = true;

  const now = performance.now();
  if (lastCaptureAt > 0) {
    const inst = 1000 / Math.max(1, now - lastCaptureAt);
    mainFps = mainFps === 0 ? inst : mainFps * 0.9 + inst * 0.1;
  }
  lastCaptureAt = now;
}

// ---------------------------------------------------------------------------
// Frame pumps — backpressure by design: at most one frame in flight, new
// frames are skipped (not queued) while the worker is busy.
// ---------------------------------------------------------------------------

function pumpCamera(): void {
  const tick = () => {
    if (workerReady && !inFlight && video.readyState >= 2 && video.videoWidth > 0) {
      sendFrame(video, video.videoWidth, video.videoHeight);
    }
    scheduleNext();
  };
  const scheduleNext = () => {
    if ("requestVideoFrameCallback" in video) {
      video.requestVideoFrameCallback(() => tick());
    } else {
      requestAnimationFrame(() => tick());
    }
  };
  scheduleNext();
}

function pumpDemo(): void {
  const scene = document.createElement("canvas");
  scene.width = DEMO_WIDTH;
  scene.height = DEMO_HEIGHT;
  scene.id = "demoscene";
  const sceneCtx = scene.getContext("2d")!;
  video.style.display = "none";
  stage.insertBefore(scene, overlayCanvas); // visible scene, overlay stays on top
  const tick = (t: number) => {
    drawDemoFrame(sceneCtx, t);
    if (workerReady && !inFlight) {
      sendFrame(scene, DEMO_WIDTH, DEMO_HEIGHT);
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

// ---------------------------------------------------------------------------
// HUD
// ---------------------------------------------------------------------------

function renderHud(): void {
  if (!hudDirty) return;
  hudDirty = false;
  const s = lastStats;
  const ctxBits = [
    appCtx.secure ? "https✓" : "https✗",
    appCtx.standalone ? "standalone" : "browser-tab",
    appCtx.ios ? "ios" : "",
    mode,
  ].filter(Boolean).join(" · ");
  hud.textContent = [
    `frame  ${s ? s.frameIndex : "—"}   ${s ? `${s.width}×${s.height}` : ""}`,
    `main   ${mainFps.toFixed(1)} fps`,
    `worker ${s ? s.workerFps.toFixed(1) : "0.0"} fps · ${s ? s.workerMs : 0} ms`,
    `luma   ${s ? s.meanLuma : "—"}   rect ${s?.darkRect ? `${s.darkRect.w}×${s.darkRect.h}` : "none"}`,
    ctxBits,
  ].join("\n");
}

setInterval(renderHud, 250);

// ---------------------------------------------------------------------------
// Boot
// ---------------------------------------------------------------------------

async function acquireCamera(): Promise<void> {
  setStatus("requesting camera…");
  try {
    await startCamera(video);
    setStatus("scanning…");
  } catch (err) {
    const msg = err instanceof CameraError ? err.message : String(err);
    setStatus(`${msg} <a href="?demo=1">run demo mode instead</a>`);
    throw err;
  }
}

async function boot(): Promise<void> {
  appCtx = detectContext();
  window.addEventListener("resize", () => overlay.draw(lastStats));

  if (appCtx.demo) {
    mode = "demo";
    startWorker();
    pumpDemo();
    return;
  }
  if (appCtx.inApp) {
    showInterstitial("inapp");
    return;
  }
  if (!appCtx.secure) {
    showInterstitial("insecure");
    return;
  }
  if (!appCtx.hasGetUserMedia) {
    showInterstitial("unsupported");
    return;
  }

  mode = "camera";
  startWorker();
  try {
    await acquireCamera();
  } catch {
    return; // status bar already points at demo mode
  }
  pumpCamera();

  // Installed (standalone) PWAs must re-acquire the stream when returning to
  // the foreground — iOS kills it silently (spec 9.3).
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && mode === "camera" && !streamAlive(video)) {
      void acquireCamera();
    }
  });
}

void boot();

// Debug handle for tests and the browser console — not part of the product UI.
declare global {
  interface Window { __prism8?: () => Record<string, unknown>; }
}
window.__prism8 = () => ({
  mode,
  workerReady,
  inFlight,
  frameIndex,
  mainFps: Math.round(mainFps * 10) / 10,
  lastStats,
});
