// Overlay drawing: maps worker rectangles from capture coordinates onto the
// on-screen video box and draws the AR frame. Debug visibility is a feature,
// not a garnish (design principle 4).

import type { Rect, StatsMessage } from "./types";

export class Overlay {
  private readonly ctx: CanvasRenderingContext2D;

  constructor(private readonly canvas: HTMLCanvasElement,
              private readonly stage: HTMLElement) {
    this.ctx = canvas.getContext("2d")!;
  }

  /** Match the overlay's pixel grid to the stage's CSS size. */
  resize(): void {
    const dpr = window.devicePixelRatio || 1;
    const { clientWidth, clientHeight } = this.stage;
    if (this.canvas.width !== clientWidth * dpr || this.canvas.height !== clientHeight * dpr) {
      this.canvas.width = clientWidth * dpr;
      this.canvas.height = clientHeight * dpr;
    }
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  /** The content box of `object-fit: contain` media inside the stage. */
  private containBox(srcW: number, srcH: number) {
    const { clientWidth: cw, clientHeight: ch } = this.stage;
    const scale = Math.min(cw / srcW, ch / srcH);
    const w = srcW * scale;
    const h = srcH * scale;
    return { x: (cw - w) / 2, y: (ch - h) / 2, scale };
  }

  draw(stats: StatsMessage | null): void {
    this.resize();
    const { clientWidth: cw, clientHeight: ch } = this.stage;
    this.ctx.clearRect(0, 0, cw, ch);
    if (!stats || !stats.darkRect) return;

    const box = this.containBox(stats.width, stats.height);
    const r: Rect = stats.darkRect;
    const x = box.x + r.x * box.scale;
    const y = box.y + r.y * box.scale;
    const w = r.w * box.scale;
    const h = r.h * box.scale;

    this.ctx.strokeStyle = "#3ddc84";
    this.ctx.lineWidth = 2;
    this.ctx.strokeRect(x, y, w, h);

    // Corner ticks, so it reads as "tracking" rather than "a box".
    const tick = Math.min(18, w / 4, h / 4);
    this.ctx.lineWidth = 4;
    this.ctx.beginPath();
    for (const [cxs, cys, dx, dy] of [
      [x, y, 1, 1], [x + w, y, -1, 1], [x, y + h, 1, -1], [x + w, y + h, -1, -1],
    ] as const) {
      this.ctx.moveTo(cxs + dx * tick, cys);
      this.ctx.lineTo(cxs, cys);
      this.ctx.lineTo(cxs, cys + dy * tick);
    }
    this.ctx.stroke();
  }
}
