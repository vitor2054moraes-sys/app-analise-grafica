import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { ProvedorIdioma } from "./util/idioma";
import "./estilo/tokens.css";
import "./estilo/app.css";

const cliente = new QueryClient({
  defaultOptions: { queries: { refetchOnWindowFocus: false, retry: 1 } },
});

createRoot(document.getElementById("raiz")!).render(
  <StrictMode>
    <QueryClientProvider client={cliente}>
      <ProvedorIdioma>
        <App />
      </ProvedorIdioma>
    </QueryClientProvider>
  </StrictMode>,
);
