import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { marked } from "marked";
import { api, type Health, type LibraryResponse, type AuditEvent, type RunResponse } from "./api";
import i18n, { SUPPORTED_LOCALES, type SupportedLocale } from "./i18n";

type Tab = "environment" | "library" | "agent" | "runbook" | "audit";

const TABS: Array<{ id: Tab; key: string }> = [
  { id: "environment", key: "tabs.environment" },
  { id: "library", key: "tabs.library" },
  { id: "agent", key: "tabs.agent" },
  { id: "runbook", key: "tabs.runbook" },
  { id: "audit", key: "tabs.audit" },
];

export default function App() {
  const { t } = useTranslation();
  const [tab, setTab] = useState<Tab>("environment");
  const [health, setHealth] = useState<Health | null>(null);

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null));
  }, []);

  return (
    <main className="console">
      <header>
        <h1>{t("app.title")}</h1>
        <p className="tagline">{t("app.tagline")}</p>
      </header>
      <nav>
        {TABS.map((tb) => (
          <button key={tb.id} className={tab === tb.id ? "active" : ""} onClick={() => setTab(tb.id)}>
            {t(tb.key)}
          </button>
        ))}
      </nav>
      {tab === "environment" && <EnvironmentPanel health={health} />}
      {tab === "library" && <LibraryPanel />}
      {tab === "agent" && <AgentPanel />}
      {tab === "runbook" && <RunbookPanel />}
      {tab === "audit" && <AuditPanel />}
    </main>
  );
}

function EnvironmentPanel({ health }: { health: Health | null }) {
  const { t } = useTranslation();
  if (!health) return <p className="muted">{t("environment.backendDown")}</p>;
  return (
    <section>
      <h2>{t("environment.heading")}</h2>
      <table>
        <tbody>
          <tr>
            <th>{t("environment.colBackend")}</th>
            <td>{health.status}</td>
          </tr>
          <tr>
            <th>{t("environment.colAgent")}</th>
            <td>{health.agent_endpoint}</td>
          </tr>
          <tr>
            <th>{t("environment.colMistral")}</th>
            <td>{health.mistral_configured ? t("environment.yes") : t("environment.no")}</td>
          </tr>
          <tr>
            <th>{t("environment.colLibrary")}</th>
            <td>{health.demo_library}</td>
          </tr>
        </tbody>
      </table>
    </section>
  );
}

function LibraryPanel() {
  const { t } = useTranslation();
  const [data, setData] = useState<LibraryResponse | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .library()
      .then((res) => {
        if (res.error) setError(res.error);
        else setData(res);
      })
      .catch((e) => setError(String(e)));
  }, []);

  if (error) return <p className="muted">{error}</p>;
  if (!data?.library) return <p className="muted">{t("library.loading")}</p>;
  return (
    <section>
      <h2>{t("library.heading", { name: data.library.name })}</h2>
      <table>
        <thead>
          <tr>
            <th>{t("library.colDocument")}</th>
            <th>{t("library.colStatus")}</th>
          </tr>
        </thead>
        <tbody>
          {(data.documents ?? []).map((d, i) => (
            <tr key={d.id ?? i}>
              <td>{d.file_name ?? d.name ?? d.id}</td>
              <td>{d.processing_status ?? "?"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

interface ChatTurn {
  role: "user" | "agent";
  text: string;
  toolEvents?: RunResponse["tool_events"];
  traceId?: string;
  error?: string;
  locale?: string;
}

function AgentPanel() {
  const { t } = useTranslation();
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [message, setMessage] = useState("");
  const [locale, setLocale] = useState<SupportedLocale>("en");
  const [busy, setBusy] = useState(false);

  const changeLocale = (l: SupportedLocale) => {
    setLocale(l);
    void i18n.changeLanguage(l);
  };

  const send = async () => {
    const text = message.trim();
    if (!text || busy) return;
    setBusy(true);
    setMessage("");
    setTurns((ts) => [...ts, { role: "user", text, locale }]);
    try {
      const res = await api.run(text, locale);
      setTurns((ts) => [
        ...ts,
        {
          role: "agent",
          text: res.final ?? "",
          toolEvents: res.tool_events,
          traceId: res.trace_id,
          error: res.error,
          locale,
        },
      ]);
    } catch (e) {
      setTurns((ts) => [...ts, { role: "agent", text: "", error: String(e) }]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section>
      <h2>{t("agent.heading")}</h2>
      <p className="muted">{t("agent.blurb")}</p>
      {turns.length === 0 && <p className="muted">{t("agent.empty")}</p>}
      <div className="chat">
        {turns.map((turn, i) => (
          <article key={i} className={`turn ${turn.role}`}>
            <div className="turn-head">
              <strong>{turn.role === "user" ? t("agent.you") : t("agent.agent")}</strong>
              {turn.locale && <span className="muted"> · {turn.locale}</span>}
            </div>
            {turn.text && <p>{turn.text}</p>}
            {turn.error && <p className="error">{turn.error}</p>}
            {turn.traceId && <p className="muted mono">{t("agent.traceId", { id: turn.traceId })}</p>}
            {(turn.toolEvents ?? []).length > 0 && (
              <div className="tool-events">
                {(turn.toolEvents ?? []).map((ev, j) => (
                  <details key={j}>
                    <summary>
                      {t("agent.tool")} <code>{ev.tool}</code>
                    </summary>
                    {ev.arguments != null && <pre>{JSON.stringify(ev.arguments, null, 2)}</pre>}
                    <pre>{JSON.stringify(ev.result, null, 2)}</pre>
                  </details>
                ))}
              </div>
            )}
          </article>
        ))}
      </div>
      <textarea
        rows={3}
        value={message}
        placeholder={t("agent.placeholder")}
        onChange={(e) => setMessage(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) void send();
        }}
      />
      <div className="row">
        <select value={locale} onChange={(e) => changeLocale(e.target.value as SupportedLocale)}>
          {SUPPORTED_LOCALES.map((l) => (
            <option key={l} value={l}>
              {l}
            </option>
          ))}
        </select>
        <button onClick={send} disabled={busy || !message.trim()}>
          {busy ? t("agent.sending") : t("agent.send")}
        </button>
        {turns.length > 0 && (
          <button className="ghost" onClick={() => setTurns([])} disabled={busy}>
            {t("agent.clear")}
          </button>
        )}
        <span className="muted">{t("agent.hint")}</span>
      </div>
    </section>
  );
}

function RunbookPanel() {
  const { t } = useTranslation();
  const [markdown, setMarkdown] = useState<string | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .runbook()
      .then((res) => {
        if (res.error || !res.markdown) setError(res.error ?? t("runbook.notFound"));
        else setMarkdown(res.markdown);
      })
      .catch((e) => setError(String(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const html = useMemo(() => (markdown ? marked.parse(markdown, { async: false }) : ""), [markdown]);

  if (error) return <p className="muted">{error}</p>;
  if (markdown === null) return <p className="muted">{t("runbook.loading")}</p>;
  // Runbook content is repo-owned (docs/demo-runbook.md), not user input.
  return (
    <section>
      <h2>{t("runbook.heading")}</h2>
      <div className="runbook" dangerouslySetInnerHTML={{ __html: html }} />
    </section>
  );
}

function AuditPanel() {
  const { t } = useTranslation();
  const [events, setEvents] = useState<AuditEvent[] | null>(null);

  useEffect(() => {
    api
      .audit()
      .then((res) => setEvents(res.events))
      .catch(() => setEvents([]));
  }, []);

  if (!events) return <p className="muted">{t("audit.loading")}</p>;
  if (events.length === 0) return <p className="muted">{t("audit.empty")}</p>;
  return (
    <section>
      <h2>{t("audit.heading")}</h2>
      <table>
        <thead>
          <tr>
            <th>{t("audit.colTime")}</th>
            <th>{t("audit.colActor")}</th>
            <th>{t("audit.colAction")}</th>
            <th>{t("audit.colOutcome")}</th>
            <th>{t("audit.colClause")}</th>
          </tr>
        </thead>
        <tbody>
          {events.map((e, i) => (
            <tr key={i}>
              <td>{e.ts?.slice(0, 19) ?? ""}</td>
              <td>{e.actor ?? ""}</td>
              <td>{e.action ?? e.raw ?? ""}</td>
              <td>{e.outcome ?? ""}</td>
              <td>{e.clause ?? ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
