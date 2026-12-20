import type { Config } from "tailwindcss";
export default {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        display: ["'Space Grotesk'", "ui-sans-serif", "system-ui", "sans-serif"],
        sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["'JetBrains Mono'", "ui-monospace", "monospace"],
      },
      colors: { ink: "#04060c", panel: "rgba(255,255,255,0.04)", line: "rgba(255,255,255,0.09)", cyan: { glow: "#5eead4" }, violet: { glow: "#a78bfa" } },
      keyframes: {
        scan: { "0%": { transform: "translateY(-10%)" }, "100%": { transform: "translateY(110%)" } },
        shimmer: { "0%": { backgroundPosition: "-200% 0" }, "100%": { backgroundPosition: "200% 0" } },
        floaty: { "0%,100%": { transform: "translateY(0)" }, "50%": { transform: "translateY(-6px)" } },
      },
      animation: { scan: "scan 1.8s cubic-bezier(.4,0,.2,1) infinite", shimmer: "shimmer 2.4s linear infinite", floaty: "floaty 5s ease-in-out infinite" },
    },
  },
  plugins: [],
} satisfies Config;
