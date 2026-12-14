import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        forest: {
          DEFAULT: "#183f32",
          deep: "#102d23",
          soft: "#265a48",
          mist: "#e4ede8",
        },
        paper: {
          DEFAULT: "#f7f3eb",
          card: "#fcfaf5",
          warm: "#efe7d8",
        },
        terracotta: {
          DEFAULT: "#c2593f",
          soft: "#f4dfd8",
        },
        ink: {
          DEFAULT: "#1e2723",
          muted: "#5b6862",
        },
      },
      fontFamily: {
        sans: ['"Noto Sans SC"', '"PingFang SC"', '"Microsoft YaHei"', "system-ui", "sans-serif"],
        serif: ['"Noto Serif SC"', '"Songti SC"', "Georgia", "serif"],
      },
      boxShadow: {
        soft: "0 10px 30px -12px rgba(24, 63, 50, 0.12)",
        card: "0 4px 18px -6px rgba(24, 63, 50, 0.08)",
      },
    },
  },
  plugins: [],
};

export default config;
