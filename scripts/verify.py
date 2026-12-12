"""Measure the react-datepicker next-month arrow while paging through months.

Serves a built copy of the demo (the dist/ folder), opens each date picker in
headless Chrome at 1280x800 so the calendar opens upward, clicks the
next-month arrow six times (December 2026 to June 2027) and records where the
arrow ends up after every click.

The run fails (exit code 1) if the "after" picker's arrow ever moves more
than 1px, or if the "before" picker's arrow never moves, so a passing run
shows both the bug and the fix.

Usage:
    pip install playwright
    python scripts/verify.py                      # checks ../dist
    python scripts/verify.py --dist path/to/dist --port 4322 --label "react-datepicker 4.25.0"

Results are printed and merged into scripts/results.json and scripts/results.md
(one section per react-datepicker version).
"""

import argparse
import datetime as dt
import functools
import http.server
import json
import sys
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

SCRIPT_DIR = Path(__file__).resolve().parent
VIEWPORT = {"width": 1280, "height": 800}
CLICKS = 6
TOLERANCE_PX = 1.0

VARIANTS = [
    ("before", "Before: no fixedHeight"),
    ("after", "After: fixedHeight"),
]

# Reads the open calendar for one variant: arrow box, month, week rows, placement.
READ_STATE_JS = """
(cls) => {
  const cal = document.querySelector('.' + cls);
  if (!cal) return null;
  const next = cal.querySelector('.react-datepicker__navigation--next');
  if (!next) return null;
  const r = next.getBoundingClientRect();
  const month = cal.querySelector('.react-datepicker__current-month');
  const popper = cal.closest('.react-datepicker-popper');
  const calBox = cal.getBoundingClientRect();
  return {
    top: r.top, left: r.left, width: r.width, height: r.height,
    month: month ? month.textContent.trim() : null,
    weeks: cal.querySelectorAll('.react-datepicker__week').length,
    placement: popper ? (popper.getAttribute('data-placement') || popper.getAttribute('data-popper-placement')) : null,
    calTop: calBox.top, calBottom: calBox.bottom, calLeft: calBox.left, calRight: calBox.right,
  };
}
"""

# Says what a click at a given viewport point would hit.
DESCRIBE_POINT_JS = """
(pt) => {
  const el = document.elementFromPoint(pt.x, pt.y);
  if (!el) return 'nothing';
  if (el.closest('.react-datepicker__navigation--next')) return 'next-month arrow';
  if (el.closest('.react-datepicker__navigation--previous')) return 'previous-month arrow';
  const cal = el.closest('.react-datepicker');
  if (!cal) {
    if (el.closest('.react-datepicker-popper')) return 'empty space just above the calendar';
    const field = el.closest('input, select, textarea, button, label, h1, h2, p');
    const target = field || el;
    const name = target.tagName.toLowerCase() + (target.classList[0] ? '.' + target.classList[0] : '');
    const text = ((field && (field.getAttribute('placeholder') || field.textContent)) || '').trim().slice(0, 30);
    return 'outside the calendar (' + name + (text ? ': "' + text + '"' : '') + ')';
  }
  const dayName = el.closest('.react-datepicker__day-name');
  if (dayName) return 'weekday label "' + dayName.textContent.trim() + '"';
  const day = el.closest('.react-datepicker__day');
  if (day) return 'day "' + day.textContent.trim() + '"';
  if (el.closest('.react-datepicker__current-month')) return 'month title';
  if (el.closest('.react-datepicker__header')) return 'calendar header';
  return 'inside the calendar';
}
"""


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def start_server(dist: Path, port: int):
    handler = functools.partial(QuietHandler, directory=str(dist))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def detect_version(dist: Path) -> str:
    pkg = dist.parent / "node_modules" / "react-datepicker" / "package.json"
    try:
        return json.loads(pkg.read_text())["version"]
    except Exception:
        return "unknown"


def launch(p):
    try:
        return p.chromium.launch(headless=True)
    except Exception:
        return p.chromium.launch(headless=True, executable_path="/usr/bin/google-chrome")


def wait_stable(page, cls, previous_month=None, timeout_s=2.0):
    """Poll every 50ms until two reads in a row agree on the arrow's top
    (and, after a click, the month has changed)."""
    deadline = time.time() + timeout_s
    last = None
    while time.time() < deadline:
        state = page.evaluate(READ_STATE_JS, cls)
        if state and (previous_month is None or state["month"] != previous_month):
            if last and abs(state["top"] - last["top"]) < 0.01 and state["month"] == last["month"]:
                return state
            last = state
        time.sleep(0.05)
    return last or page.evaluate(READ_STATE_JS, cls)


def centre(state):
    return {"x": state["left"] + state["width"] / 2, "y": state["top"] + state["height"] / 2}


def inside(pt, state):
    return (state["left"] <= pt["x"] <= state["left"] + state["width"]
            and state["top"] <= pt["y"] <= state["top"] + state["height"])


def close_calendar(page, cls):
    page.keyboard.press("Escape")
    page.mouse.click(VIEWPORT["width"] - 8, 8)
    try:
        page.wait_for_selector("." + cls, state="detached", timeout=3000)
    except Exception:
        pass


def run_variant(page, variant):
    cls = f"cal-{variant}"
    page.click(f"#{variant}-input")
    page.wait_for_selector(f".{cls} .react-datepicker__navigation--next", state="visible", timeout=5000)
    first = wait_stable(page, cls)
    top0 = first["top"]
    steps = [{
        "click": 0,
        "month": first["month"],
        "weeks": first["weeks"],
        "placement": first["placement"],
        "arrow_top": round(first["top"], 1),
        "moved_px": 0.0,
        "prev_spot_on_arrow": None,
        "at_prev_spot": None,
    }]
    prev = first
    for i in range(1, CLICKS + 1):
        page.click(f".{cls} .react-datepicker__navigation--next")
        state = wait_stable(page, cls, previous_month=prev["month"])
        pt = centre(prev)
        steps.append({
            "click": i,
            "month": state["month"],
            "weeks": state["weeks"],
            "placement": state["placement"],
            "arrow_top": round(state["top"], 1),
            "moved_px": round(state["top"] - top0, 1),
            "prev_spot_on_arrow": inside(pt, state),
            "at_prev_spot": page.evaluate(DESCRIBE_POINT_JS, pt),
        })
        prev = state
    close_calendar(page, cls)
    return steps


def markdown_table(steps):
    rows = [
        "| Click | Month shown | Week rows | Opens | Arrow top (px) | Arrow moved since opening (px) | Arrow still under the last click spot? | What's at the last click spot |",
        "|---:|---|---:|---|---:|---:|---|---|",
    ]
    for s in steps:
        on = "" if s["prev_spot_on_arrow"] is None else ("yes" if s["prev_spot_on_arrow"] else "**no**")
        at = s["at_prev_spot"] or ""
        click = "opened" if s["click"] == 0 else str(s["click"])
        rows.append(f"| {click} | {s['month']} | {s['weeks']} | {s['placement']} | {s['arrow_top']} | {s['moved_px']:+.1f} | {on} | {at} |")
    return "\n".join(rows)


def write_results(out_dir: Path, label: str, entry: dict):
    json_path = out_dir / "results.json"
    data = {}
    if json_path.exists():
        try:
            data = json.loads(json_path.read_text())
        except Exception:
            data = {}
    data[label] = entry
    json_path.write_text(json.dumps(data, indent=2) + "\n")

    lines = [
        "# Arrow position checks",
        "",
        "Generated by `scripts/verify.py`: headless Chrome, 1280×800 window, date field near the bottom of the window "
        "so the calendar opens upward. Each picker opens on December 2026 and the next-month arrow is clicked six times. "
        "\"Arrow moved\" is measured from where the arrow was when the calendar opened; negative means it moved up.",
        "",
    ]
    for lbl, e in data.items():
        lines.append(f"## {lbl}")
        lines.append("")
        lines.append(f"Chrome {e.get('chrome', '?')}, run {e.get('generated_at', '?')}. Result: **{'pass' if e.get('pass') else 'fail'}**.")
        lines.append("")
        for key, title in VARIANTS:
            v = e["variants"][key]
            lines.append(f"### {title}")
            lines.append("")
            lines.append(markdown_table(v["steps"]))
            lines.append("")
            lines.append(f"Largest arrow movement: {v['max_abs_moved_px']:.1f}px.")
            lines.append("")
    (out_dir / "results.md").write_text("\n".join(lines))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dist", type=Path, default=SCRIPT_DIR.parent / "dist", help="built demo folder (default: ../dist)")
    ap.add_argument("--port", type=int, default=4321)
    ap.add_argument("--label", default=None, help='heading for this run, e.g. "react-datepicker 4.25.0"')
    ap.add_argument("--out-dir", type=Path, default=SCRIPT_DIR, help="where results.json/results.md go (default: scripts/)")
    args = ap.parse_args()

    dist = args.dist.resolve()
    if not (dist / "index.html").exists():
        sys.exit(f"No index.html in {dist}. Run `npm run build` first.")
    version = detect_version(dist)
    label = args.label or f"react-datepicker {version}"

    server = start_server(dist, args.port)
    try:
        with sync_playwright() as p:
            browser = launch(p)
            page = browser.new_page(viewport=VIEWPORT)
            page.goto(f"http://127.0.0.1:{args.port}/", wait_until="networkidle")
            variants = {}
            for key, title in VARIANTS:
                steps = run_variant(page, key)
                variants[key] = {
                    "title": title,
                    "steps": steps,
                    "max_abs_moved_px": max(abs(s["moved_px"]) for s in steps),
                }
            chrome = browser.version
            browser.close()
    finally:
        server.shutdown()
        server.server_close()

    before_moves = variants["before"]["max_abs_moved_px"] > TOLERANCE_PX
    after_still = variants["after"]["max_abs_moved_px"] <= TOLERANCE_PX
    passed = before_moves and after_still

    entry = {
        "label": label,
        "react_datepicker_version": version,
        "viewport": VIEWPORT,
        "chrome": chrome,
        "generated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "pass": passed,
        "variants": variants,
    }

    print(f"\n{label} (Chrome {chrome})")
    for key, title in VARIANTS:
        print(f"\n{title}")
        print(markdown_table(variants[key]["steps"]))
        print(f"Largest arrow movement: {variants[key]['max_abs_moved_px']:.1f}px")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    write_results(args.out_dir, label, entry)

    if not before_moves:
        print("\nFAIL: the arrow without fixedHeight never moved, so the bug did not reproduce.")
    if not after_still:
        print(f"\nFAIL: the arrow with fixedHeight moved more than {TOLERANCE_PX}px.")
    if passed:
        print("\nPASS: the arrow moves without fixedHeight and stays put with it.")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
