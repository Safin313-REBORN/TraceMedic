(function () {
  try {
    var k = "tracemedic-theme";
    var v = localStorage.getItem(k);
    var t =
      v === "light" || v === "dark"
        ? v
        : window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
          ? "dark"
          : "light";
    document.documentElement.setAttribute("data-theme", t);
  } catch {
    document.documentElement.setAttribute("data-theme", "light");
  }
})();
