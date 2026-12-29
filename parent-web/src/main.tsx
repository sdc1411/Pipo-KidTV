import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { AlertProvider } from "./contexts/AlertContext";
import { KidWebApp } from "./kid/KidWebApp";
import "./styles/pipo.css";

const isKidRoute =
  typeof window !== "undefined" &&
  (window.location.pathname === "/kid" || window.location.pathname.startsWith("/kid/"));

if (isKidRoute) {
  document.title = "PIPO Bé — Học & Đổi Quà";
  const manifestLink = document.querySelector<HTMLLinkElement>('link[rel="manifest"]');
  if (manifestLink) {
    manifestLink.href = "/kid-manifest.webmanifest";
  } else {
    const link = document.createElement("link");
    link.rel = "manifest";
    link.href = "/kid-manifest.webmanifest";
    document.head.appendChild(link);
  }
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    {isKidRoute ? (
      <AlertProvider>
        <KidWebApp />
      </AlertProvider>
    ) : (
      <App />
    )}
  </React.StrictMode>,
);
