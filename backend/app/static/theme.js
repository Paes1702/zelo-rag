(function () {
  const STORAGE_KEY = "zelo-theme";

  function readStoredTheme() {
    try {
      return localStorage.getItem(STORAGE_KEY);
    } catch (err) {
      return null;
    }
  }

  function apply(theme) {
    if (theme === "dark") {
      document.documentElement.setAttribute("data-theme", "dark");
    } else {
      document.documentElement.removeAttribute("data-theme");
    }
  }

  function set(theme) {
    try {
      localStorage.setItem(STORAGE_KEY, theme);
    } catch (err) {
      // localStorage unavailable (private mode, etc.) — theme just won't persist.
    }
    apply(theme);
  }

  function current() {
    return readStoredTheme() === "dark" ? "dark" : "light";
  }

  function toggle() {
    set(current() === "dark" ? "light" : "dark");
  }

  // Applied immediately (before first paint, since this script is loaded at
  // the top of <head>) so there's no flash of the wrong theme on reload.
  apply(readStoredTheme());

  window.ZeloTheme = { set, current, toggle };
})();