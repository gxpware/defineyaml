// Light or dark, decided before the page draws. The server writes the preference
// ("system", "light", "dark") into <html data-appearance>; style.css reads data-theme.
const systemDark = matchMedia("(prefers-color-scheme: dark)");

function applyAppearance(wanted) {
  const root = document.documentElement;
  if (wanted) root.dataset.appearance = wanted;
  const { appearance } = root.dataset;
  root.dataset.theme = appearance === "light" || appearance === "dark" ? appearance : systemDark.matches ? "dark" : "light";
}

applyAppearance();
systemDark.addEventListener("change", () => applyAppearance());
