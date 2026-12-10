export type Theme = "dark" | "light";

const KEY = "truthlens.theme";

// Browser storage can throw (private windows, blocked storage): the UI must work without it.
export function loadTheme(): Theme {
  try {
    return localStorage.getItem(KEY) === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
}

export function saveTheme(theme: Theme): void {
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    /* preference simply isn't remembered */
  }
}

export function applyTheme(theme: Theme): void {
  document.documentElement.classList.toggle("light", theme === "light");
}
