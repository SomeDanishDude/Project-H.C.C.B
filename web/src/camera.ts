// Camera acquisition and lifecycle (spec 9.3).

export class CameraError extends Error {
  constructor(public readonly reason: string, message: string) {
    super(message);
  }
}

function explain(err: unknown): CameraError {
  const name = err instanceof DOMException ? err.name : "";
  switch (name) {
    case "NotAllowedError":
    case "SecurityError":
      return new CameraError("permission denied",
        "Camera permission was denied. Allow camera access for this site and reload.");
    case "NotFoundError":
    case "OverconstrainedError":
      return new CameraError("no camera",
        "No usable camera was found on this device.");
    case "NotReadableError":
    case "AbortError":
      return new CameraError("camera busy",
        "The camera is in use by another app. Close it and reload.");
    default:
      return new CameraError("camera failed",
        `Could not start the camera (${name || String(err)}).`);
  }
}

export async function startCamera(video: HTMLVideoElement): Promise<MediaStream> {
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: {
        facingMode: { ideal: "environment" },
        // 720p first: threshold + finder scan cost scales with frame pixels,
        // and dropping capture resolution is the first perf lever (spec 9.3).
        width: { ideal: 1280 },
        height: { ideal: 720 },
      },
    });
  } catch (err) {
    throw explain(err);
  }
  video.srcObject = stream;
  try {
    await video.play();
  } catch {
    // Autoplay of a muted, playsinline stream is allowed everywhere we target;
    // if play() still rejects, the next user gesture will start it.
  }
  return stream;
}

export function stopCamera(video: HTMLVideoElement): void {
  const stream = video.srcObject as MediaStream | null;
  stream?.getTracks().forEach((t) => t.stop());
  video.srcObject = null;
}

export function streamAlive(video: HTMLVideoElement): boolean {
  const stream = video.srcObject as MediaStream | null;
  return !!stream && stream.getVideoTracks().some((t) => t.readyState === "live");
}
