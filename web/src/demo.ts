// Demo frame source: an animated synthetic scene painted into the capture
// canvas, so the whole pipeline (canvas -> getImageData -> transferred buffer
// -> worker -> overlay) is verifiable on machines without a camera.

const MODULE_COLORS = ["#000000", "#0000FF", "#00FF00", "#00FFFF",
                       "#FF0000", "#FF00FF", "#FFFF00", "#FFFFFF"];

export const DEMO_WIDTH = 960;
export const DEMO_HEIGHT = 540;

export function drawDemoFrame(ctx: CanvasRenderingContext2D, t: number): void {
  const w = DEMO_WIDTH;
  const h = DEMO_HEIGHT;
  ctx.fillStyle = "#e8e6e0";
  ctx.fillRect(0, 0, w, h);

  // A wandering dark square standing in for "a symbol somewhere in frame".
  const size = h * 0.38;
  const cx = w / 2 + Math.sin(t / 1300) * w * 0.24;
  const cy = h / 2 + Math.cos(t / 1700) * h * 0.18;
  const x0 = cx - size / 2;
  const y0 = cy - size / 2;

  ctx.fillStyle = "#111111";
  ctx.fillRect(x0, y0, size, size);

  // A rainbow of PRISM-8 palette cells inside, because morale is engineering.
  const cell = size / 10;
  for (let gy = 0; gy < 8; gy++) {
    for (let gx = 0; gx < 8; gx++) {
      ctx.fillStyle = MODULE_COLORS[(gx + gy + Math.floor(t / 400)) % 8];
      ctx.fillRect(x0 + cell + gx * cell, y0 + cell + gy * cell, cell - 1, cell - 1);
    }
  }
}
