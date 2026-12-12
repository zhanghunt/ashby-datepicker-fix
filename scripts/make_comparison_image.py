"""Build images/demo-before-after.png from the demo build.

Opens both date pickers in headless Chrome (1280x800, calendars open upward),
screenshots December 2026, January 2027 and February 2027 for each, and lays
them out as two rows (no fixedHeight / fixedHeight) by three months, with a
dashed line at December's next-arrow height and a ring around the arrow.

Usage:
    npm run build
    pip install playwright pillow
    python scripts/make_comparison_image.py            # uses ../dist
    python scripts/make_comparison_image.py --dist path/to/dist --out images/demo-before-after.png
"""

import argparse
import functools
import http.server
import io
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

SCRIPT_DIR = Path(__file__).resolve().parent
VIEWPORT = {"width": 1280, "height": 800}
SCALE = 2  # device pixel ratio for crisp screenshots

ROWS = [("before", "Before: no fixedHeight"), ("after", "After: fixedHeight")]
MONTHS = ["December 2026", "January 2027", "February 2027"]

FONT_DIR = Path("/usr/share/fonts/opentype/inter")
RED = (214, 40, 40)
INK = (30, 34, 45)
GREY = (95, 100, 112)
FRAME = (200, 204, 212)

GEOMETRY_JS = """
(cls) => {
  const cal = document.querySelector('.' + cls);
  if (!cal) return null;
  const box = (el) => { const r = el.getBoundingClientRect(); return {left: r.left, top: r.top, right: r.right, bottom: r.bottom}; };
  const next = cal.querySelector('.react-datepicker__navigation--next');
  const input = document.querySelector('#' + cls.replace('cal-', '') + '-input');
  return {
    month: cal.querySelector('.react-datepicker__current-month').textContent.trim(),
    weeks: cal.querySelectorAll('.react-datepicker__week').length,
    arrow: box(next), cal: box(cal), input: box(input),
  };
}
"""


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def font(name, size):
    # Inter on Linux, Segoe UI on Windows, Pillow's built-in font otherwise.
    bold = "SemiBold" in name
    candidates = [
        FONT_DIR / name,
        Path("C:/Windows/Fonts") / ("seguisb.ttf" if bold else "segoeui.ttf"),
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(str(path), size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def launch(p):
    try:
        return p.chromium.launch(headless=True)
    except Exception:
        return p.chromium.launch(headless=True, executable_path="/usr/bin/google-chrome")


def wait_stable(page, cls, previous_month=None, timeout_s=2.0):
    deadline = time.time() + timeout_s
    last = None
    while time.time() < deadline:
        g = page.evaluate(GEOMETRY_JS, cls)
        if g and (previous_month is None or g["month"] != previous_month):
            if last and abs(g["arrow"]["top"] - last["arrow"]["top"]) < 0.01 and g["month"] == last["month"]:
                return g
            last = g
        time.sleep(0.05)
    return last


def capture(dist: Path, port: int):
    """Returns {variant: [(screenshot PIL image, geometry), ...] for the three months}."""
    handler = functools.partial(QuietHandler, directory=str(dist))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    shots = {}
    try:
        with sync_playwright() as p:
            browser = launch(p)
            page = browser.new_page(viewport=VIEWPORT, device_scale_factor=SCALE)
            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            for variant, _ in ROWS:
                cls = f"cal-{variant}"
                page.click(f"#{variant}-input")
                page.wait_for_selector(f".{cls} .react-datepicker__navigation--next", state="visible")
                g = wait_stable(page, cls)
                states = []
                for i in range(len(MONTHS)):
                    if i > 0:
                        # Click the arrow where it is now, as a person would.
                        a = g["arrow"]
                        page.mouse.move((a["left"] + a["right"]) / 2, (a["top"] + a["bottom"]) / 2)
                        page.mouse.down()
                        page.mouse.up()
                        g = wait_stable(page, cls, previous_month=g["month"])
                    # Park the pointer where the arrow was in December, so the
                    # screenshot shows what the next click would hit.
                    a0 = states[0][1]["arrow"] if states else g["arrow"]
                    page.mouse.move((a0["left"] + a0["right"]) / 2, (a0["top"] + a0["bottom"]) / 2)
                    page.wait_for_timeout(150)
                    img = Image.open(io.BytesIO(page.screenshot())).convert("RGB")
                    states.append((img, g))
                assert [s[1]["month"] for s in states] == MONTHS, [s[1]["month"] for s in states]
                page.keyboard.press("Escape")
                page.mouse.click(VIEWPORT["width"] - 8, 8)
                page.wait_for_timeout(300)
                shots[variant] = states
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    return shots


def dashed_hline(draw, x0, x1, y, color, dash=12, gap=8, width=3):
    x = x0
    while x < x1:
        draw.line([(x, y), (min(x + dash, x1), y)], fill=color, width=width)
        x += dash + gap


def compose(shots, out: Path):
    # One crop box per row (same size for both rows), in CSS px.
    pad = 28
    crops = {}
    for variant, states in shots.items():
        geos = [g for _, g in states]
        left = min(g["cal"]["left"] for g in geos) - pad
        top = min(g["cal"]["top"] for g in geos) - pad - 10
        bottom = max(g["input"]["bottom"] for g in geos) + 6  # stop above the readout text
        crops[variant] = [left, top, bottom]
    width_css = max(g["cal"]["right"] - g["cal"]["left"] for st in shots.values() for _, g in st) + pad * 2 + 150
    height_css = max(b - t for _, t, b in crops.values())

    panel_w = int(width_css * SCALE)
    panel_h = int(height_css * SCALE)
    target_w = 560  # output px per panel
    k = target_w / panel_w
    pw, ph = target_w, int(panel_h * k)

    f_title = font("Inter-SemiBold.otf", 26)
    f_col = font("Inter-SemiBold.otf", 20)
    f_small = font("Inter-Regular.otf", 17)

    M, GAP, ROW_GAP = 28, 22, 34
    head_h = 46  # row title
    col_h = 30   # column title
    cap_h = 30   # caption under panel
    W = M * 2 + pw * 3 + GAP * 2
    row_h = head_h + col_h + ph + cap_h
    H = M + row_h * 2 + ROW_GAP + M

    canvas = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(canvas)

    for r, (variant, title) in enumerate(ROWS):
        states = shots[variant]
        left, top, _ = crops[variant]
        y_row = M + r * (row_h + ROW_GAP)
        d.text((M, y_row), title, font=f_title, fill=INK)
        dec_arrow = states[0][1]["arrow"]
        ref_y = ((dec_arrow["top"] + dec_arrow["bottom"]) / 2 - top) * SCALE * k
        for c, (img, g) in enumerate(states):
            x0 = M + c * (pw + GAP)
            y0 = y_row + head_h + col_h
            box = (int(left * SCALE), int(top * SCALE), int(left * SCALE) + panel_w, int(top * SCALE) + panel_h)
            panel = img.crop(box).resize((pw, ph), Image.LANCZOS)
            canvas.paste(panel, (x0, y0))
            d.rectangle([x0 - 1, y0 - 1, x0 + pw, y0 + ph], outline=FRAME, width=1)
            d.text((x0, y_row + head_h), f"{g['month']} ({g['weeks']} week rows)", font=f_col, fill=INK)
            dashed_hline(d, x0, x0 + pw, y0 + ref_y, RED, width=2)
            a = g["arrow"]
            cx = ((a["left"] + a["right"]) / 2 - left) * SCALE * k + x0
            cy = ((a["top"] + a["bottom"]) / 2 - top) * SCALE * k + y0
            rr = 22
            d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=RED, width=4)
            moved = round(a["top"] - dec_arrow["top"])
            cap = "arrow hasn't moved" if moved == 0 else f"arrow moved {abs(moved)}px {'up' if moved < 0 else 'down'}"
            d.text((x0, y0 + ph + 6), cap, font=f_small, fill=RED if moved else GREY)

    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    return canvas.size


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dist", type=Path, default=SCRIPT_DIR.parent / "dist")
    ap.add_argument("--port", type=int, default=4323)
    ap.add_argument("--out", type=Path, default=SCRIPT_DIR.parent / "images" / "demo-before-after.png")
    args = ap.parse_args()
    shots = capture(args.dist.resolve(), args.port)
    size = compose(shots, args.out)
    print(f"wrote {args.out} {size[0]}x{size[1]}")


if __name__ == "__main__":
    main()
