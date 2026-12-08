(function () {
  var path = window.location.pathname.replace(/\/+$/, "") || "/";
  var hash = window.location.hash.toLowerCase();
  var page =
    path === "/guide" || hash === "#guide"
      ? "guide"
      : path === "/legal-aid" || hash === "#legal-aid"
        ? "legal-aid"
        : path === "/cases" || hash === "#cases"
          ? "cases"
          : "workspace";
  document.documentElement.setAttribute("data-page", page);
  try {
    if (window.sessionStorage.getItem("briefcase_intro_seen") !== "1") {
      document.documentElement.classList.add("briefcase-intro-pending");
    }
  } catch {}
})();
