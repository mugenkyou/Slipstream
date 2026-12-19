import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import "./styles.css";
import "./pages.css";
import "./steps.css";

// Some Android WebViews resolve vh/dvh to 0; the real window height is always right.
const fit = () => {
  document.documentElement.style.setProperty("--app-h", `${window.innerHeight}px`);
  document.documentElement.style.setProperty("--app-w", `${window.innerWidth}px`);
};
fit();
addEventListener("resize", fit);

// A page that stays open (the phone app) picks up a new build by itself instead of showing the old screen forever.
import { api } from "./api.js";
let build = null;
setInterval(async () => {
  try {
    const { build: now } = await api("/api/v1/build");
    if (build === null) build = now;
    else if (now && now !== build) location.reload();
  } catch { /* offline: try again later */ }
}, 15000);

createRoot(document.getElementById("root")).render(<App />);
