import type { Theme } from "../services/theme";

interface Props {
  theme: Theme;
  onToggleTheme: () => void;
}

export function Header({ theme, onToggleTheme }: Props) {
  return (
    <header className="flex items-start justify-between gap-3">
      <div>
        <h1 className="text-lg font-semibold tracking-tight">TruthLens</h1>
        <p className="text-xs text-muted">
          AI-assisted media authenticity assessment. Results are indicative and can be wrong.
        </p>
      </div>
      <button
        type="button"
        onClick={onToggleTheme}
        aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
        className="shrink-0 rounded-md border border-line px-2 py-1 text-xs text-muted transition-colors hover:text-fg focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        {theme === "dark" ? "Light" : "Dark"}
      </button>
    </header>
  );
}
