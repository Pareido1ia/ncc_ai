const readerHeader = document.querySelector(".reader-header");
if (readerHeader) {
  const updateHeaderHeight = () => {
    const height = readerHeader.getBoundingClientRect().height;
    document.documentElement.style.setProperty("--reader-header-height", `${height}px`);
  };
  updateHeaderHeight();
  if ("ResizeObserver" in window) {
    new ResizeObserver(updateHeaderHeight).observe(readerHeader, { box: "border-box" });
  }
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

const volumePicker = document.querySelector("#reader-volume-select");
if (volumePicker) {
  const volumeTrees = [...document.querySelectorAll("[data-volume-tree]")];
  const showSelectedVolume = () => {
    const selectedTree = volumeTrees.find((tree) => tree.dataset.volumeTree === volumePicker.value);
    for (const tree of volumeTrees) {
      const visible = tree === selectedTree;
      tree.hidden = !visible;
      tree.style.display = visible ? "block" : "none";
    }
    document.querySelector("#reader-volume-trees")?.scrollTo({ top: 0, behavior: "smooth" });
  };
  volumePicker.addEventListener("change", showSelectedVolume);
  volumePicker.addEventListener("input", showSelectedVolume);
}
