// Message protocol between the main thread and the frame worker.
// Frames cross the boundary as TRANSFERRED ArrayBuffers (never structured-cloned:
// a plain postMessage clones ~8 MB per 1080p frame — spec 9.3).

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** main -> worker: one RGBA frame; `buffer` is transferred. */
export interface FrameMessage {
  type: "frame";
  buffer: ArrayBuffer;
  width: number;
  height: number;
  frameIndex: number;
  /** performance.now() at capture, main-thread clock */
  sentAt: number;
}

/** worker -> main: worker booted and wants the first frame. */
export interface ReadyMessage {
  type: "ready";
}

/** worker -> main: proof the frame arrived, plus a rectangle to draw.
 * Zero decoding happens here — that is the point of M3.5. */
export interface StatsMessage {
  type: "stats";
  frameIndex: number;
  width: number;
  height: number;
  meanLuma: number;
  /** bbox of dark content in capture coordinates, or null */
  darkRect: Rect | null;
  /** ms the worker spent on this frame */
  workerMs: number;
  /** worker-side smoothed frames/sec */
  workerFps: number;
}

export type WorkerOut = ReadyMessage | StatsMessage;
