import { Moon, RotateCcw, Sun, UtensilsCrossed } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { Theme } from "@/hooks/useTheme";

interface AppHeaderProps {
  theme: Theme;
  onToggleTheme: () => void;
  showReset?: boolean;
  onReset?: () => void;
}

export function AppHeader({
  theme,
  onToggleTheme,
  showReset = false,
  onReset,
}: AppHeaderProps) {
  return (
    <header className="no-print border-b border-[var(--border)] bg-[var(--surface)]/85 backdrop-blur-md">
      <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
        <div className="flex items-center gap-3">
          <div
            className="flex h-10 w-10 items-center justify-center rounded-xl bg-[var(--accent)] text-[var(--accent-fg)] shadow-sm"
            aria-hidden="true"
          >
            <UtensilsCrossed className="h-5 w-5" />
          </div>
          <div>
            <div className="flex items-baseline gap-2">
              <span className="font-[var(--font-heading)] text-lg font-extrabold tracking-tight sm:text-xl">
                Andaaz Se
              </span>
              <span className="text-sm font-semibold text-[var(--accent)]" lang="hi">
                अंदाज़ से
              </span>
            </div>
            <p className="hidden text-xs text-[var(--ink-muted)] sm:block">
              Honest Hinglish recipes — never invented numbers
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {showReset && onReset && (
            <Button variant="outline" size="sm" onClick={onReset}>
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>New video</span>
            </Button>
          )}
          <Button
            variant="ghost"
            size="icon"
            onClick={onToggleTheme}
            aria-label={
              theme === "dark" ? "Switch to light theme" : "Switch to dark theme"
            }
            title={theme === "dark" ? "Light mode" : "Dark mode"}
          >
            {theme === "dark" ? (
              <Sun className="h-4 w-4" aria-hidden="true" />
            ) : (
              <Moon className="h-4 w-4" aria-hidden="true" />
            )}
          </Button>
        </div>
      </div>
    </header>
  );
}
