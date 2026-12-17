import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import "./index.css";
import App from "./App";
import { setBakeryClock } from "./lib/api";

// The cream bakery theme is the default; dark mode is only used when chosen with the sidebar toggle.
if (localStorage.getItem("fovea.theme") === "dark") {
  document.documentElement.classList.add("dark");
}

function render() {
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </StrictMode>,
  );
}

// Learn the bakery's timezone before the first render so pickup times are never shown on a wrong clock.
fetch("/api/health")
  .then((r) => (r.ok ? r.json() : null))
  .then((h) => setBakeryClock(h?.bakery_timezone))
  .catch(() => undefined)
  .finally(render);
