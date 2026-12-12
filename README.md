# Ashby date picker: month arrows move between clicks

On Ashby application forms, the calendar for a Date question opens above the field when the field is near the bottom of the window. The calendar then changes height from month to month, so the previous-month and next-month arrows move up or down between clicks and repeated clicks land in the wrong place.

## Problem

![Three months of the date picker with the next-month arrow moving between clicks](images/datepicker-arrows-move.png)

I took these screenshots on December 12, 2026, on the "What is your graduation date?" question of Ramp's Software Engineering Intern, Frontend application (jobs.ashbyhq.com/ramp). Each panel is one click after the one before it. In the January and February panels, the mouse pointer sits where the next-month arrow was before that click.

## Steps to reproduce

1. Open an Ashby application form with a Date question, such as [Ramp's Software Engineering Intern, Frontend application](https://jobs.ashbyhq.com/ramp/a13ae586-f4cb-4385-8822-c42b9b54ed74/application).
2. Scroll until the date field sits near the bottom of the window, so the calendar has no room to open below it.
3. Click the field. The calendar opens above it.
4. Click the next-month arrow several times without moving the mouse. Within a month or two, a click lands on a weekday label or outside the calendar.

## Cause

The Date question uses react-datepicker. With no room below the field, the popper flips to `data-placement="top-start"` and is positioned by its bottom edge (`bottom: 0` plus a `translate3d` transform), so the bottom of the calendar stays put while the top moves whenever the calendar changes height.

A month needs five or six week rows, depending on the weekday it starts on. On the live form, the calendar measured 326px tall for a five-row month and 373px for a six-row month. The header holding both arrows sits at the top, so it moves 47px every time the row count changes. Going from December 2026 to January 2027 moved the next-month arrow up a row, and the next click landed on the "SA" weekday label. Going from January to February moved it back down, and the spot where the arrow had been was outside the calendar.

The form's DatePicker leaves `fixedHeight` unset. Reaching a June 2031 graduation date from December 2026 takes 54 clicks on the next-month arrow, and the arrow moves each time a month needs a different number of rows than the one before it.

## Fix

```jsx
<DatePicker
  selected={selected}
  onChange={onChange}
  popperPlacement="bottom-start"
  fixedHeight // always render six week rows
/>
```

`fixedHeight` makes react-datepicker render six week rows for every month (its `FIXED_HEIGHT_STANDARD_WEEK_COUNT` is 6), so the calendar keeps one height and the arrows stay in place whichever way the popper opens. The prop exists in both the 4.x and 9.x releases (checked on 4.25.0 and 9.1.0). In five-row months, the extra row holds the first days of the next month, greyed out the same way the leading days from the previous month already are.

## Demo

This repo contains a small Vite + React page with two copies of the same date field, both near the bottom of the window so their calendars open upward. One matches the live form and leaves out `fixedHeight`; the other adds it. Both calendars open on December 2026, and a line under each field reports how far the next-month arrow has moved since the calendar opened. The demo uses react-datepicker 9.1.0 with its default stylesheet, where a week row is 32px tall, so the arrow jumps 32px here instead of the 47px measured on Ashby's form.

```
npm install
npm run dev
```

The same commands work in PowerShell on Windows. Vite prints a local URL (usually http://localhost:5173) to open in a browser.

To run it in the browser without installing anything, use [Open in StackBlitz](https://stackblitz.com/github/zhanghunt/ashby-datepicker-fix).

![The demo's date field before and after adding fixedHeight](images/demo-before-after.png)

## Verification

`scripts/verify.py` opens each calendar in headless Chrome with a 1280×800 window, clicks the next-month arrow six times from December 2026 to June 2027, and records where the arrow is after each click. I ran it against react-datepicker 9.1.0 and against 4.25.0, the last 4.x release. Version 4.x anchors the calendar by its bottom edge with a CSS transform, the same way the live Ramp form does.

| react-datepicker | `fixedHeight` | Arrow top from December to June (px) | Largest move | Clicks where the arrow had moved away from the last click spot |
|---|---|---|---:|---:|
| 9.1.0 | off | 417, 385, 417, 417, 417, 385, 417 | 32px | 4 of 6 |
| 9.1.0 | on | 385 every month | 0px | 0 of 6 |
| 4.25.0 | off | 428.3, 395.8, 428.3, 428.3, 428.3, 395.8, 428.3 | 32.5px | 4 of 6 |
| 4.25.0 | on | 395.8 every month | 0px | 0 of 6 |

The per-click tables are in [scripts/results.md](scripts/results.md).

To rerun the measurements, run `npm run build` and then `python scripts/verify.py`, which needs `pip install playwright` and `playwright install chromium`.

## Optional improvement

Adding `showMonthDropdown` and `showYearDropdown` to the same DatePicker lets candidates pick the month and year directly. For questions that only need a month and year, such as a graduation date, `showMonthYearPicker` swaps the day grid for a grid of months. With either option, reaching a date several years away takes two or three clicks.
