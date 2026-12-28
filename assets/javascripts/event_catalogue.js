// Sorting and filtering for the event and domain catalogue pages, whose tables
// docs_hooks/event_catalogue.py and domain_catalogue.py write. Loaded on every page, but does nothing
// where there's no `.event-catalogue`. Each row carries its kind and whether
// that's certain as data attributes, so nothing is read back out of the cells
// but the text being searched or sorted.

(function () {
  "use strict";

  function setUp(root) {
    if (root.dataset.ready) {
      return;
    }
    root.dataset.ready = "true";
    const controls = root.querySelector(".ec-controls");
    const tbody = root.querySelector("tbody");
    const rows = Array.from(tbody.rows);
    const text = new Map(rows.map((row) => [row, row.textContent.toLowerCase()]));
    const search = controls.querySelector("input[type=search]");
    const kinds = Array.from(controls.querySelectorAll("input[data-kind]"));
    // Only the event catalogue has entries it isn't certain of
    const certain = controls.querySelector("input[data-certain]");
    // Upcoming or going on the dev branch: only there with a dev branch scan
    const changes = Array.from(controls.querySelectorAll("input[name=ec-change]"));
    const count = controls.querySelector(".ec-count");

    // Safari restyles the page for every row changed while it's on show, which
    // froze it for a minute on the domain catalogue, so change them off the page
    function offPage(change) {
      const next = tbody.nextSibling;
      const table = tbody.parentNode;
      tbody.remove();
      change();
      table.insertBefore(tbody, next);
    }

    function filter() {
      const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
      const shown = new Set(kinds.filter((box) => box.checked).map((box) => box.dataset.kind));
      const change = (changes.find((radio) => radio.checked) || { value: "" }).value;
      const changed = [];
      let showing = 0;
      for (const row of rows) {
        const match =
          (!change || row.dataset.change === change) &&
          shown.has(row.dataset.kind) &&
          (!certain?.checked || row.dataset.certain === "true") &&
          words.every((word) => text.get(row).includes(word));
        if (row.hidden === match) {
          changed.push(row);
        }
        showing += match ? 1 : 0;
      }
      if (changed.length) {
        offPage(() => changed.forEach((row) => (row.hidden = !row.hidden)));
      }
      count.textContent = `Showing ${showing} of ${rows.length}`;
    }

    const headings = Array.from(root.querySelectorAll("thead th"));
    headings.forEach((heading, column) => {
      heading.querySelector("button").addEventListener("click", () => {
        const ascending = heading.getAttribute("aria-sort") !== "ascending";
        headings.forEach((other) => other.removeAttribute("aria-sort"));
        heading.setAttribute("aria-sort", ascending ? "ascending" : "descending");
        const key = (row) => row.cells[column].textContent.trim().toLowerCase();
        rows.sort((a, b) => {
          const [x, y] = [key(a), key(b)];
          // Empty cells last, whichever way round
          if (!x || !y) {
            return !x - !y;
          }
          return (ascending ? 1 : -1) * x.localeCompare(y, undefined, { numeric: true });
        });
        offPage(() => tbody.append(...rows));
      });
    });

    for (const input of [search, certain, ...kinds, ...changes].filter(Boolean)) {
      input.addEventListener("input", filter);
    }
    controls.hidden = false;
    filter();
  }

  function setUpAll() {
    document.querySelectorAll(".event-catalogue").forEach(setUp);
  }

  // The theme's instant navigation swaps pages in without reloading, and
  // tells subscribers to document$ each time it does.
  if (typeof document$ !== "undefined") {
    document$.subscribe(setUpAll);
  } else {
    document.addEventListener("DOMContentLoaded", setUpAll);
  }
})();
