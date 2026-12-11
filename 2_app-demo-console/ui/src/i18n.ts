/**
 * Console chrome i18n. Three layers of localization exist in this app; this
 * module owns only layer 1 (UI chrome). Layer 2 (agent answers) is driven by
 * the `locale` field on /api/run; layer 3 (deterministic tool strings) is
 * localized in the UI from message keys, never via the model — legal clause
 * codes stay in English in the audit trail, verbatim.
 *
 * English is the source of truth: every other catalog must define exactly the
 * same key set and placeholders (enforced by tests/catalog.test.ts).
 */
import i18n from "i18next";
import { initReactI18next } from "react-i18next";

export const SUPPORTED_LOCALES = ["en", "es", "fr", "de", "it", "el"] as const;
export type SupportedLocale = (typeof SUPPORTED_LOCALES)[number];

const en = {
  app: {
    title: "EU Public-Sector Agent Demo Kit",
    tagline: "The agent reasons, the policy decides, the platform proves it.",
  },
  tabs: {
    environment: "Environment",
    library: "Library",
    agent: "Agent console",
    runbook: "Runbook",
    audit: "Audit log",
  },
  environment: {
    backendDown: "Console backend unreachable.",
    heading: "Environment",
    colBackend: "Console backend",
    colAgent: "Agent endpoint",
    colMistral: "Mistral configured",
    colLibrary: "Demo library",
    yes: "yes",
    no: "no",
  },
  library: {
    heading: "Library — {{name}}",
    colDocument: "Document",
    colStatus: "Status",
    loading: "Loading library…",
  },
  agent: {
    heading: "Agent console",
    blurb:
      "Governed agent: the model proposes tool calls; the tool layer decides. Tool events appear below each answer.",
    empty: "No messages yet — ask a question below.",
    you: "You",
    agent: "Agent",
    tool: "tool:",
    placeholder: "Ask the agent…",
    sending: "Running…",
    send: "Send",
    clear: "Clear",
    hint: "⌘/Ctrl+Enter to send",
    traceId: "trace_id: {{id}}",
  },
  runbook: {
    heading: "Demo runbook",
    loading: "Loading runbook…",
    notFound: "Runbook not found.",
  },
  audit: {
    heading: "Audit log",
    loading: "Loading…",
    empty: "No audit events yet (outputs/audit.jsonl).",
    colTime: "Time",
    colActor: "Actor",
    colAction: "Action",
    colOutcome: "Outcome",
    colClause: "Clause",
  },
};

const es = {
  app: {
    title: "Kit de demostración de agentes para el sector público de la UE",
    tagline: "El agente razona, la política decide, la plataforma lo demuestra.",
  },
  tabs: {
    environment: "Entorno",
    library: "Biblioteca",
    agent: "Consola del agente",
    runbook: "Guía de demostración",
    audit: "Registro de auditoría",
  },
  environment: {
    backendDown: "No se puede acceder al backend de la consola.",
    heading: "Entorno",
    colBackend: "Backend de la consola",
    colAgent: "Endpoint del agente",
    colMistral: "Mistral configurado",
    colLibrary: "Biblioteca de demostración",
    yes: "sí",
    no: "no",
  },
  library: {
    heading: "Biblioteca — {{name}}",
    colDocument: "Documento",
    colStatus: "Estado",
    loading: "Cargando biblioteca…",
  },
  agent: {
    heading: "Consola del agente",
    blurb:
      "Agente gobernado: el modelo propone llamadas a herramientas; la capa de herramientas decide. Los eventos de herramientas aparecen debajo de cada respuesta.",
    empty: "Aún no hay mensajes: haga una pregunta abajo.",
    you: "Usted",
    agent: "Agente",
    tool: "herramienta:",
    placeholder: "Pregunte al agente…",
    sending: "Ejecutando…",
    send: "Enviar",
    clear: "Borrar",
    hint: "⌘/Ctrl+Intro para enviar",
    traceId: "trace_id: {{id}}",
  },
  runbook: {
    heading: "Guía de demostración",
    loading: "Cargando guía…",
    notFound: "Guía no encontrada.",
  },
  audit: {
    heading: "Registro de auditoría",
    loading: "Cargando…",
    empty: "Aún no hay eventos de auditoría (outputs/audit.jsonl).",
    colTime: "Hora",
    colActor: "Actor",
    colAction: "Acción",
    colOutcome: "Resultado",
    colClause: "Cláusula",
  },
};

const fr = {
  app: {
    title: "Kit de démo agentique pour le secteur public de l'UE",
    tagline: "L'agent raisonne, la politique décide, la plateforme le prouve.",
  },
  tabs: {
    environment: "Environnement",
    library: "Bibliothèque",
    agent: "Console de l'agent",
    runbook: "Guide de démo",
    audit: "Journal d'audit",
  },
  environment: {
    backendDown: "Backend de la console inaccessible.",
    heading: "Environnement",
    colBackend: "Backend de la console",
    colAgent: "Point de terminaison de l'agent",
    colMistral: "Mistral configuré",
    colLibrary: "Bibliothèque de démo",
    yes: "oui",
    no: "non",
  },
  library: {
    heading: "Bibliothèque — {{name}}",
    colDocument: "Document",
    colStatus: "Statut",
    loading: "Chargement de la bibliothèque…",
  },
  agent: {
    heading: "Console de l'agent",
    blurb:
      "Agent gouverné : le modèle propose des appels d'outils ; la couche d'outils décide. Les événements d'outils apparaissent sous chaque réponse.",
    empty: "Aucun message pour l'instant — posez une question ci-dessous.",
    you: "Vous",
    agent: "Agent",
    tool: "outil :",
    placeholder: "Posez une question à l'agent…",
    sending: "Exécution…",
    send: "Envoyer",
    clear: "Effacer",
    hint: "⌘/Ctrl+Entrée pour envoyer",
    traceId: "trace_id : {{id}}",
  },
  runbook: {
    heading: "Guide de démo",
    loading: "Chargement du guide…",
    notFound: "Guide introuvable.",
  },
  audit: {
    heading: "Journal d'audit",
    loading: "Chargement…",
    empty: "Aucun événement d'audit pour l'instant (outputs/audit.jsonl).",
    colTime: "Heure",
    colActor: "Acteur",
    colAction: "Action",
    colOutcome: "Résultat",
    colClause: "Clause",
  },
};

const de = {
  app: {
    title: "EU-Agenten-Demokit für den öffentlichen Sektor",
    tagline: "Der Agent denkt nach, die Richtlinie entscheidet, die Plattform weist es nach.",
  },
  tabs: {
    environment: "Umgebung",
    library: "Bibliothek",
    agent: "Agentenkonsole",
    runbook: "Demo-Leitfaden",
    audit: "Auditprotokoll",
  },
  environment: {
    backendDown: "Konsolen-Backend nicht erreichbar.",
    heading: "Umgebung",
    colBackend: "Konsolen-Backend",
    colAgent: "Agent-Endpunkt",
    colMistral: "Mistral konfiguriert",
    colLibrary: "Demo-Bibliothek",
    yes: "ja",
    no: "nein",
  },
  library: {
    heading: "Bibliothek — {{name}}",
    colDocument: "Dokument",
    colStatus: "Status",
    loading: "Bibliothek wird geladen…",
  },
  agent: {
    heading: "Agentenkonsole",
    blurb:
      "Geregelter Agent: Das Modell schlägt Toolaufrufe vor; die Tool-Schicht entscheidet. Tool-Ereignisse erscheinen unter jeder Antwort.",
    empty: "Noch keine Nachrichten — stellen Sie unten eine Frage.",
    you: "Sie",
    agent: "Agent",
    tool: "Tool:",
    placeholder: "Fragen Sie den Agenten…",
    sending: "Läuft…",
    send: "Senden",
    clear: "Löschen",
    hint: "⌘/Strg+Enter zum Senden",
    traceId: "trace_id: {{id}}",
  },
  runbook: {
    heading: "Demo-Leitfaden",
    loading: "Leitfaden wird geladen…",
    notFound: "Leitfaden nicht gefunden.",
  },
  audit: {
    heading: "Auditprotokoll",
    loading: "Wird geladen…",
    empty: "Noch keine Audit-Ereignisse (outputs/audit.jsonl).",
    colTime: "Zeit",
    colActor: "Akteur",
    colAction: "Aktion",
    colOutcome: "Ergebnis",
    colClause: "Klausel",
  },
};

const it = {
  app: {
    title: "Kit dimostrativo agentico per il settore pubblico UE",
    tagline: "L'agente ragiona, la politica decide, la piattaforma lo dimostra.",
  },
  tabs: {
    environment: "Ambiente",
    library: "Libreria",
    agent: "Console dell'agente",
    runbook: "Guida demo",
    audit: "Registro di controllo",
  },
  environment: {
    backendDown: "Backend della console non raggiungibile.",
    heading: "Ambiente",
    colBackend: "Backend della console",
    colAgent: "Endpoint dell'agente",
    colMistral: "Mistral configurato",
    colLibrary: "Libreria demo",
    yes: "sì",
    no: "no",
  },
  library: {
    heading: "Libreria — {{name}}",
    colDocument: "Documento",
    colStatus: "Stato",
    loading: "Caricamento libreria…",
  },
  agent: {
    heading: "Console dell'agente",
    blurb:
      "Agente governato: il modello propone le chiamate agli strumenti; il livello strumenti decide. Gli eventi degli strumenti appaiono sotto ogni risposta.",
    empty: "Ancora nessun messaggio: fai una domanda qui sotto.",
    you: "Tu",
    agent: "Agente",
    tool: "strumento:",
    placeholder: "Chiedi all'agente…",
    sending: "Esecuzione…",
    send: "Invia",
    clear: "Cancella",
    hint: "⌘/Ctrl+Invio per inviare",
    traceId: "trace_id: {{id}}",
  },
  runbook: {
    heading: "Guida demo",
    loading: "Caricamento guida…",
    notFound: "Guida non trovata.",
  },
  audit: {
    heading: "Registro di controllo",
    loading: "Caricamento…",
    empty: "Ancora nessun evento di controllo (outputs/audit.jsonl).",
    colTime: "Ora",
    colActor: "Attore",
    colAction: "Azione",
    colOutcome: "Esito",
    colClause: "Clausola",
  },
};

const el = {
  app: {
    title: "Πακέτο επίδειξης πρακτόρων για τον δημόσιο τομέα της ΕΕ",
    tagline: "Ο πράκτορας συλλογίζεται, η πολιτική αποφασίζει, η πλατφόρμα το αποδεικνύει.",
  },
  tabs: {
    environment: "Περιβάλλον",
    library: "Βιβλιοθήκη",
    agent: "Κονσόλα πράκτορα",
    runbook: "Οδηγός επίδειξης",
    audit: "Καταγραφή ελέγχου",
  },
  environment: {
    backendDown: "Το backend της κονσόλας δεν είναι προσβάσιμο.",
    heading: "Περιβάλλον",
    colBackend: "Backend κονσόλας",
    colAgent: "Τελικό σημείο πράκτορα",
    colMistral: "Το Mistral έχει ρυθμιστεί",
    colLibrary: "Βιβλιοθήκη επίδειξης",
    yes: "ναι",
    no: "όχι",
  },
  library: {
    heading: "Βιβλιοθήκη — {{name}}",
    colDocument: "Έγγραφο",
    colStatus: "Κατάσταση",
    loading: "Φόρτωση βιβλιοθήκης…",
  },
  agent: {
    heading: "Κονσόλα πράκτορα",
    blurb:
      "Καθοδηγούμενος πράκτορας: το μοντέλο προτείνει κλήσεις εργαλείων· το στρώμα εργαλείων αποφασίζει. Τα συμβάντα εργαλείων εμφανίζονται κάτω από κάθε απάντηση.",
    empty: "Δεν υπάρχουν μηνύματα ακόμη — υποβάλετε ερώτηση παρακάτω.",
    you: "Εσείς",
    agent: "Πράκτορας",
    tool: "εργαλείο:",
    placeholder: "Ρωτήστε τον πράκτορα…",
    sending: "Εκτέλεση…",
    send: "Αποστολή",
    clear: "Καθαρισμός",
    hint: "⌘/Ctrl+Enter για αποστολή",
    traceId: "trace_id: {{id}}",
  },
  runbook: {
    heading: "Οδηγός επίδειξης",
    loading: "Φόρτωση οδηγού…",
    notFound: "Ο οδηγός δεν βρέθηκε.",
  },
  audit: {
    heading: "Καταγραφή ελέγχου",
    loading: "Φόρτωση…",
    empty: "Δεν υπάρχουν συμβάντα ελέγχου (outputs/audit.jsonl).",
    colTime: "Ώρα",
    colActor: "Δράσας",
    colAction: "Ενέργεια",
    colOutcome: "Αποτέλεσμα",
    colClause: "Ρήτρα",
  },
};

i18n.use(initReactI18next).init({
  resources: {
    en: { translation: en },
    es: { translation: es },
    fr: { translation: fr },
    de: { translation: de },
    it: { translation: it },
    el: { translation: el },
  },
  lng: "en",
  fallbackLng: "en",
  interpolation: { escapeValue: false },
});

export default i18n;
