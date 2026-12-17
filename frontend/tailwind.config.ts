import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        navy: {
          950: "#050914",
          900: "#091022",
          850: "#0d162e",
          800: "#121d3b",
        },
      },
    },
  },
  plugins: [],
};

export default config;
