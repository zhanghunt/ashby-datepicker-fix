import { useRef, useState } from "react";
import DatePicker from "react-datepicker";
import "react-datepicker/dist/react-datepicker.css";

// Start both calendars on December 2026 (5 week rows) so the first click
// lands on January 2027 (6 week rows), the same steps as the screenshots.
const START_MONTH = new Date(2026, 11, 1);

// Wait for React to re-render and the popper to reposition before measuring.
function afterPopperSettles(callback) {
  requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(callback, 100)));
}

function PickerCard({ variant, title, fixedHeight }) {
  const [selected, setSelected] = useState(null);
  const [readout, setReadout] = useState("Calendar closed");
  const baselineTop = useRef(null);

  function measure(resetBaseline) {
    afterPopperSettles(() => {
      const calendar = document.querySelector(`.cal-${variant}`);
      if (!calendar) return;
      const nextArrow = calendar.querySelector(".react-datepicker__navigation--next");
      const month = calendar.querySelector(".react-datepicker__current-month")?.textContent ?? "";
      const weekRows = calendar.querySelectorAll(".react-datepicker__week").length;
      const top = nextArrow.getBoundingClientRect().top;
      if (resetBaseline || baselineTop.current === null) baselineTop.current = top;
      const moved = Math.round(top - baselineTop.current);
      const direction = moved < 0 ? " up" : moved > 0 ? " down" : "";
      setReadout(`${month} · ${weekRows} week rows · arrow moved ${Math.abs(moved)}px${direction}`);
    });
  }

  function handleClose() {
    baselineTop.current = null;
    setReadout("Calendar closed");
  }

  return (
    <section className={`card card-${variant}`}>
      <h2>{title}</h2>
      <label htmlFor={`${variant}-input`}>
        What is your graduation date?<span className="required" aria-hidden="true">*</span>
      </label>
      <DatePicker
        id={`${variant}-input`}
        className="date-input"
        calendarClassName={`cal-${variant}`}
        placeholderText="Pick date..."
        selected={selected}
        onChange={setSelected}
        openToDate={START_MONTH}
        popperPlacement="bottom-start"
        onCalendarOpen={() => measure(true)}
        onMonthChange={() => measure(false)}
        onCalendarClose={handleClose}
        // The fix: always render six week rows, so the calendar keeps one height.
        fixedHeight={fixedHeight}
      />
      <p className="readout" data-testid={`${variant}-readout`}>
        {readout}
      </p>
    </section>
  );
}

export default function App() {
  return (
    <div className="page">
      <header className="intro">
        <h1>Date picker month arrows move when the calendar opens upward</h1>
        <p>
          Both fields sit at the bottom of the window, so their calendars open upward. Open either
          one and click the next-month arrow a few times, watching the arrow and the readout under
          the field.
        </p>
        <p>
          The two pickers are identical except for <code>fixedHeight</code> on the right one.
        </p>
      </header>
      <main className="cards">
        <PickerCard variant="before" title="Before: current behavior" fixedHeight={false} />
        <PickerCard variant="after" title="After: with fixedHeight" fixedHeight />
      </main>
    </div>
  );
}
