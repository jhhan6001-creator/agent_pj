import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@xyflow/react/dist/style.css";
import "./index.css";
import App from "./App";
import { AuthProvider } from "./context/AuthContext";

// v0.85: 글자 크기 [기본 15px | 크게 17px] — 첫 화면부터 적용 (깜빡임 방지)
try { if (localStorage.getItem("rdax.fontSize") === "large") document.documentElement.dataset.font = "large"; } catch { /* ignore */ }

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AuthProvider>
      <App />
    </AuthProvider>
  </StrictMode>,
);
