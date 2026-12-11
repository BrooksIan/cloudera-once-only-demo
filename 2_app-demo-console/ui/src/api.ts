/** Typed client for the console BFF (/api/*). The BFF owns all upstream calls. */

export interface Health {
  status: string;
  agent_endpoint: "ok" | "unreachable" | "not-configured";
  mistral_configured: boolean;
  demo_library: string;
}

export interface RunResponse {
  final?: string;
  tool_events?: Array<{ tool: string; arguments: unknown; result: unknown }>;
  trace_id?: string;
  error?: string;
}

export interface LibraryDocument {
  id?: string;
  file_name?: string;
  name?: string;
  processing_status?: string;
}

export interface LibraryResponse {
  library?: { id: string; name: string };
  documents?: LibraryDocument[];
  error?: string;
}

export interface AuditEvent {
  ts?: string;
  trace_id?: string;
  actor?: string;
  action?: string;
  outcome?: string;
  clause?: string | null;
  raw?: string;
}

export interface RunbookResponse {
  markdown?: string;
  error?: string;
}

async function get<T>(path: string): Promise<T> {
  const res = await fetch(path, { headers: { accept: "application/json" } });
  return (await res.json()) as T;
}

export const api = {
  health: () => get<Health>("/api/health"),
  library: () => get<LibraryResponse>("/api/library"),
  audit: () => get<{ events: AuditEvent[] }>("/api/audit"),
  runbook: () => get<RunbookResponse>("/api/runbook"),
  run: async (message: string, locale: string): Promise<RunResponse> => {
    const res = await fetch("/api/run", {
      method: "POST",
      headers: { "content-type": "application/json", accept: "application/json" },
      body: JSON.stringify({ message, locale }),
    });
    return (await res.json()) as RunResponse;
  },
};
