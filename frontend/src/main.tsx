import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { DocumentSubmitPage } from "./features/DocumentSubmitPage";
import "./index.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <DocumentSubmitPage />
  </StrictMode>,
);
