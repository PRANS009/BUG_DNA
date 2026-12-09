export default {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "rgb(var(--canvas) / <alpha-value>)",
        surface: "rgb(var(--surface) / <alpha-value>)",
        navigation: "rgb(var(--navigation) / <alpha-value>)",
        "violet-ink": "rgb(var(--violet-ink) / <alpha-value>)",
      },
    },
  },
};
