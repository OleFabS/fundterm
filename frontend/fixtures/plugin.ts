import type { Plugin } from "vite";
import { fixtureApi } from "./sec";

export function secFixtures(startConfigured: boolean): Plugin {
  const respond = fixtureApi(startConfigured);
  return {
    name: "fundterm-sec-fixtures",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        const url = new URL(request.url ?? "/", "http://localhost");
        if (!url.pathname.startsWith("/api/")) return next();
        let json = "";
        request.on("data", (chunk: string) => { json += chunk; });
        request.on("end", () => {
          try {
            const [status, payload] = respond(url, request.method ?? "GET", json ? JSON.parse(json) : undefined);
            response.writeHead(status, { "Content-Type": "application/json" });
            response.end(JSON.stringify(payload));
          } catch {
            response.writeHead(400, { "Content-Type": "application/json" });
            response.end(JSON.stringify({ detail: "Ungültige Fixture-Anfrage." }));
          }
        });
      });
    },
  };
}
