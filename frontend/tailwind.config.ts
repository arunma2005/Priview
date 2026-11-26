import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "var(--color-bg)",
        ink: "var(--color-text)",
        terracotta: {
          DEFAULT: "var(--color-primary)",
          hover: "var(--color-primary-hover)",
        },
        blush: "var(--color-secondary)",
        taupe: "var(--color-accent)",
        borderWarm: "var(--color-border)",
        surface: "var(--color-surface)",
      },
      fontFamily: {
        sans: [
          "Inter",
          "-apple-system",
          "BlinkMacSystemFont",
          "Segoe UI",
          "Roboto",
          "sans-serif",
        ],
      },
    },
  },
  plugins: [],
} satisfies Config;
