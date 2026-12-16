"use client";

import { toggleTheme, useTheme } from "@/lib/theme";
import { Icon } from "./Icons";

export function ThemeToggle() {
  const dark = useTheme() === "dark";
  const label = dark ? "Switch to light theme" : "Switch to dark theme";
  return (
    <button type="button" className="btn-icon" onClick={toggleTheme} aria-label={label} title={label}>
      <Icon name={dark ? "sun" : "moon"} />
    </button>
  );
}
