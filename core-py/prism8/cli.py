"""prism8 CLI — encode / decode / capacity."""

import sys

import click

from . import layout, rs
from .encode import encode as encode_symbol
from .decode import decode_png
from .payload import TYPE_TEXT, TYPE_URL, TYPE_BYTES
from .render import to_png, to_svg, DEFAULT_SCALE, DEFAULT_QUIET_ZONE

TYPE_NAMES = {"text": TYPE_TEXT, "url": TYPE_URL, "bytes": TYPE_BYTES}


@click.group()
def cli():
    """PRISM-8 — a personal 8-color 2D barcode (SPEC v1.0)."""
    # Windows consoles default to a legacy codepage; decoded payloads are UTF-8.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass


@cli.command("encode")
@click.argument("content")
@click.option("-v", "--version", type=click.IntRange(1, 4), default=None,
              help="Symbol version 1-4 (default: smallest that fits).")
@click.option("-e", "--ecc", type=click.Choice(["L", "M", "H"]), default="M",
              help="Error-correction level (default M).")
@click.option("-t", "--type", "ptype", type=click.Choice(list(TYPE_NAMES)), default="text",
              help="Payload type (default text).")
@click.option("-o", "--output", default="out.png", help="Output PNG path.")
@click.option("--svg", "svg_path", default=None, help="Also emit SVG to this path.")
@click.option("--scale", type=int, default=DEFAULT_SCALE, help="Pixels per module (PNG).")
@click.option("--quiet-zone", type=int, default=DEFAULT_QUIET_ZONE,
              help="Quiet-zone width in modules (min 2).")
@click.option("--gray", is_flag=True,
              help="Render tone-safe grays for B/W printers (decodes via grayscale mode).")
def encode_cmd(content, version, ecc, ptype, output, svg_path, scale, quiet_zone, gray):
    """Encode CONTENT into a PRISM-8 symbol."""
    body = content.encode("utf-8") if ptype != "bytes" else content.encode("latin-1")
    result = encode_symbol(body, TYPE_NAMES[ptype], version=version, ecc=ecc)
    import os
    for p in (output, svg_path):
        if p and os.path.dirname(p):
            os.makedirs(os.path.dirname(p), exist_ok=True)
    if gray:
        from .render import to_gray_png
        to_gray_png(result.matrix, output, scale=scale, quiet_zone=quiet_zone)
    else:
        to_png(result.matrix, output, scale=scale, quiet_zone=quiet_zone)
    if svg_path:
        to_svg(result.matrix, svg_path, quiet_zone=quiet_zone)
    s = layout.side(result.version)
    click.echo(
        f"V{result.version} ({s}x{s}) @ {result.ecc}, mask m{result.mask}, "
        f"{len(body)} body bytes / {rs.net_payload(result.version, result.ecc)} net capacity "
        f"-> {output}" + (f" + {svg_path}" if svg_path else "")
    )


@cli.command("decode")
@click.argument("image", type=click.Path(exists=True))
@click.option("--debug", "debug_dir", default=None,
              help="Run the full photo chain and write the 7 debug views here.")
def decode_cmd(image, debug_dir):
    """Decode a PRISM-8 symbol from an IMAGE (clean render, screenshot, photo)."""
    if debug_dir:
        import numpy as np
        from PIL import Image as PILImage
        from .photo import decode_photo
        from .debugviz import save_views
        with PILImage.open(image) as im:
            img = np.asarray(im.convert("RGB"))
        result, trace = decode_photo(img)
        written = save_views(trace, result, debug_dir)
        click.echo(f"debug views: {len(written)} files in {debug_dir}"
                   + (f" (failed at stage: {trace.fail_stage})" if not result.ok else ""))
    else:
        result = decode_png(image)
    if not result.ok:
        click.echo(f"FAIL: {result.reason}")
        sys.exit(1)
    header = f"OK: V{result.version} @ {result.ecc}, mask m{result.mask}, type {result.ptype}"
    if result.reason:
        header += f"  [{result.reason}]"
    if result.flags:
        header += f"  flags: {', '.join(result.flags)}"
    click.echo(header)
    if result.text is not None:
        click.echo(result.text)
    elif result.wifi is not None:
        w = result.wifi
        click.echo(f"ssid={w['ssid']!r} auth={w['auth']} hidden={w['hidden']}")
    else:
        click.echo(result.body.hex())


@cli.command("capacity")
def capacity_cmd():
    """Print the version/ECC capacity table (net user bytes)."""
    click.echo("Version  Size    Net @L  Net @M  Net @H")
    for v in layout.VERSIONS:
        s = layout.side(v)
        click.echo(
            f"V{v}       {s}x{s}  "
            + "  ".join(f"{rs.net_payload(v, e):6d}" for e in ("L", "M", "H"))
        )


if __name__ == "__main__":
    cli()
