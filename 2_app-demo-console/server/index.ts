/**
 * EU Public-Sector Agent Demo Kit — TypeScript console BFF (Fastify).
 *
 * Thin by design: no business logic lives here. It serves the built React UI,
 * proxies the governed agent model endpoint (action=run contract, unchanged),
 * exposes the Mistral Libraries API document list, tails the tool-layer audit
 * trail, and serves the demo runbook. All governance stays in the Python tool
 * layer.
 */
import path from "node:path";
import { fileURLToPath } from "node:url";
import { readFileSync, existsSync } from "node:fs";
import Fastify, { type FastifyInstance } from "fastify";
import fastifyStatic from "@fastify/static";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

// Repo root = two levels up from 2_app-demo-console/server
const REPO_ROOT = path.resolve(__dirname, "..", "..");
const UI_DIST = path.resolve(__dirname, "..", "ui", "dist");
const RUNBOOK_PATH = path.join(REPO_ROOT, "docs", "demo-runbook.md");

export interface ConsoleConfig {
  port: number;
  host: string;
  agentEndpointUrl: string;
  agentEndpointToken: string;
  mistralBaseUrl: string;
  mistralApiKey: string;
  demoLibraryName: string;
}

export function loadConfig(overrides: Partial<ConsoleConfig> = {}): ConsoleConfig {
  return {
    port: Number(overrides.port ?? process.env.PORT ?? process.env.CDSW_APP_PORT ?? 8502),
    host: overrides.host ?? process.env.HOST ?? "127.0.0.1",
    agentEndpointUrl: (overrides.agentEndpointUrl ?? process.env.AGENT_ENDPOINT_URL ?? "").replace(/\/+$/, ""),
    agentEndpointToken: overrides.agentEndpointToken ?? process.env.AGENT_ENDPOINT_TOKEN ?? "",
    mistralBaseUrl: (overrides.mistralBaseUrl ?? process.env.MISTRAL_BASE_URL ?? "https://api.mistral.cloudera-applied-ai.com").replace(/\/+$/, ""),
    mistralApiKey: overrides.mistralApiKey ?? process.env.MISTRAL_API_KEY ?? "",
    demoLibraryName: overrides.demoLibraryName ?? process.env.DEMO_LIBRARY_NAME ?? "Public Sector Use Cases",
  };
}

export function buildApp(config: ConsoleConfig, options: { serveUi?: boolean } = {}): FastifyInstance {
  const app = Fastify({ logger: false });

  app.get("/api/health", async () => {
    let endpoint: "ok" | "unreachable" | "not-configured" = "not-configured";
    if (config.agentEndpointUrl) {
      try {
        const res = await fetch(`${config.agentEndpointUrl}/health`, {
          method: "POST",
          headers: jsonHeaders(config),
          body: JSON.stringify({}),
          signal: AbortSignal.timeout(5000),
        });
        endpoint = res.ok ? "ok" : "unreachable";
      } catch {
        endpoint = "unreachable";
      }
    }
    return {
      status: "ok",
      agent_endpoint: endpoint,
      mistral_configured: Boolean(config.mistralApiKey),
      demo_library: config.demoLibraryName,
    };
  });

  app.post("/api/run", async (request, reply) => {
    const { message, locale } = (request.body ?? {}) as { message?: string; locale?: string };
    if (!message || !message.trim()) {
      return reply.code(400).send({ error: "message is required" });
    }
    if (!config.agentEndpointUrl) {
      return reply.code(503).send({
        error: "agent endpoint not configured",
        hint: "set AGENT_ENDPOINT_URL to the CML model endpoint",
      });
    }
    try {
      const res = await fetch(`${config.agentEndpointUrl}/invocations`, {
        method: "POST",
        headers: jsonHeaders(config),
        body: JSON.stringify({ action: "run", message: message.trim(), locale: locale ?? "en" }),
        signal: AbortSignal.timeout(300_000),
      });
      const body = (await res.json()) as object;
      return reply.code(res.status).send(body);
    } catch (err) {
      return reply.code(502).send({ error: `agent endpoint unreachable: ${String(err)}` });
    }
  });

  app.get("/api/library", async (_request, reply) => {
    if (!config.mistralApiKey) {
      return reply.code(503).send({ error: "MISTRAL_API_KEY not configured" });
    }
    try {
      const libsRes = await fetch(`${config.mistralBaseUrl}/v1/libraries`, {
        headers: { Authorization: `Bearer ${config.mistralApiKey}`, accept: "application/json" },
        signal: AbortSignal.timeout(15_000),
      });
      if (!libsRes.ok) {
        return reply.code(libsRes.status).send({ error: `libraries list failed: HTTP ${libsRes.status}` });
      }
      const libs = (await libsRes.json()) as { data?: Array<{ id: string; name: string }> };
      const library = (libs.data ?? []).find((l) => l.name === config.demoLibraryName);
      if (!library) {
        return reply.code(404).send({ error: `library "${config.demoLibraryName}" not found` });
      }
      const docsRes = await fetch(`${config.mistralBaseUrl}/v1/libraries/${library.id}/documents?limit=50`, {
        headers: { Authorization: `Bearer ${config.mistralApiKey}`, accept: "application/json" },
        signal: AbortSignal.timeout(15_000),
      });
      const docs = docsRes.ok ? ((await docsRes.json()) as { data?: unknown[] }).data ?? [] : [];
      return {
        library: { id: library.id, name: library.name },
        documents: docs,
      };
    } catch (err) {
      return reply.code(502).send({ error: `libraries API unreachable: ${String(err)}` });
    }
  });

  app.get("/api/audit", async () => {
    const auditPath = path.join(REPO_ROOT, "outputs", "audit.jsonl");
    if (!existsSync(auditPath)) return { events: [] };
    const lines = readFileSync(auditPath, "utf-8").split("\n").filter(Boolean);
    const events = lines.slice(-200).map((line) => {
      try {
        return JSON.parse(line);
      } catch {
        return { raw: line };
      }
    });
    return { events };
  });

  app.get("/api/runbook", async (_request, reply) => {
    if (!existsSync(RUNBOOK_PATH)) {
      return reply.code(404).send({ error: "runbook not found" });
    }
    return { markdown: readFileSync(RUNBOOK_PATH, "utf-8") };
  });

  // Serve the built SPA (ui/dist).
  if (options.serveUi && existsSync(UI_DIST)) {
    app.register(fastifyStatic, { root: UI_DIST });
  }

  // API routes always answer JSON 404s; unknown non-API routes fall back to the SPA.
  app.setNotFoundHandler((request, reply) => {
    if (request.url.startsWith("/api/")) {
      return reply.code(404).send({ error: "not found" });
    }
    if (options.serveUi && existsSync(path.join(UI_DIST, "index.html"))) {
      return reply.type("text/html").send(readFileSync(path.join(UI_DIST, "index.html")));
    }
    return reply.code(404).send({ error: "not found" });
  });

  return app;
}

function jsonHeaders(config: ConsoleConfig): Record<string, string> {
  const headers: Record<string, string> = { "content-type": "application/json", accept: "application/json" };
  if (config.agentEndpointToken) headers.authorization = `Bearer ${config.agentEndpointToken}`;
  return headers;
}

// Run directly (not under test): build with defaults and listen.
const isMain = process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1]);
if (isMain) {
  const config = loadConfig();
  const app = buildApp(config, { serveUi: true });
  app
    .listen({ port: config.port, host: config.host })
    .then(() => console.log(`demo console BFF listening on http://${config.host}:${config.port}`))
    .catch((err) => {
      console.error(err);
      process.exit(1);
    });
}
