const readerHeader = document.querySelector(".reader-header");
if (readerHeader) {
  const updateHeaderHeight = () => {
    const height = readerHeader.getBoundingClientRect().height;
    document.documentElement.style.setProperty("--reader-header-height", `${height}px`);
  };
  updateHeaderHeight();
  new ResizeObserver(updateHeaderHeight).observe(readerHeader, { box: "border-box" });
}

document.querySelectorAll(".markdown-body table").forEach((table) => {
  const header = table.querySelector("thead tr");
  if (!header) return;

  const dateColumns = [...header.cells]
    .map((cell, index) => ({ index, label: cell.textContent.trim() }))
    .filter(({ label }) => /\bdate\b/i.test(label))
    .map(({ index }) => index);

  for (const row of table.rows) {
    for (const index of dateColumns) {
      row.cells[index]?.classList.add("date-cell");
    }
  }
});

const tocDetails = document.querySelector(".reader-toc details");
if (tocDetails) {
  const desktop = window.matchMedia("(min-width: 1000px)");
  const setTocState = () => { tocDetails.open = desktop.matches; };
  setTocState();
  desktop.addEventListener("change", setTocState);
  tocDetails.addEventListener("click", (event) => {
    if (!desktop.matches && event.target.closest('a[href^="#"]')) tocDetails.open = false;
  });
}
