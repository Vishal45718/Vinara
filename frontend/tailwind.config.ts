import type { Config } from "tailwindcss";

// Every color resolves to a semantic CSS variable defined in src/app/globals.css.
// Components must use these names (bg-surface, text-muted, ...) and never raw hex values.
const token = (name: string) => `rgb(var(--${name}) / <alpha-value>)`;

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: token("color-canvas"),
        surface: token("color-surface"),
        raised: token("color-surface-raised"),
        hover: token("color-surface-hover"),
        line: token("color-border"),
        "line-strong": token("color-border-strong"),
        content: token("color-text"),
        muted: token("color-text-muted"),
        faint: token("color-text-faint"),
        accent: token("color-accent"),
        "accent-strong": token("color-accent-strong"),
        "on-accent": token("color-on-accent"),
        danger: token("color-danger"),
        success: token("color-success"),
      },
      fontFamily: {
        sans: ["var(--font-sans)"],
        display: ["var(--font-display)"],
      },
      borderRadius: { tile: "var(--radius-tile)", control: "var(--radius-control)" },
      height: { player: "var(--player-height)" },
      width: { sidebar: "var(--sidebar-width)" },
    },
  },
  plugins: [],
};

export default config;
