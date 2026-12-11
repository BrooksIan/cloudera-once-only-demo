"""Once-only agent loop against the Mistral deployment (OpenAI-compatible API).

The model narrates and chooses which fields to request; the harness binds the
program and case ID server-side, executes tools with enforcement, and writes
the audit trail. The model never sees the raw scope registry - only the
summary - and can never widen its own scope.
"""

from __future__ import annotations

import os

import httpx

from . import audit, tools_core
from .registry import load_registry, scope_summary

MAX_STEPS = 8


def _base_url() -> str:
    url = os.environ["MISTRAL_BASE_URL"].strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        # AMP install often drops the scheme; default to HTTPS.
        url = f"https://{url}"
    return url


def _headers() -> dict:
    return {"Authorization": f"Bearer {os.environ['MISTRAL_API_KEY']}", "content-type": "application/json"}


def _model() -> str:
    return os.environ.get("MISTRAL_MODEL") or "mistral-medium-latest"


PROGRAM = "childcare-subsidy-2026"
CASE_ID = "NSIA-CS-2026-0512"

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_register_fields",
            "description": (
                "Retrieve permitted register fields for the childcare-subsidy application "
                "(once-only pre-fill). Request ONLY the fields needed for pre-fill; "
                "out-of-scope requests are refused and logged."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "fields": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Field names to retrieve, e.g. ['income_net_monthly']",
                    },
                },
                "required": ["fields"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_discrepancy",
            "description": (
                "Deterministically compare two values for the same field with their as-of "
                "dates. Returns match, conflict, or conflict+stale. Use whenever a register "
                "value conflicts with or is older than another source."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "field": {"type": "string"},
                    "value_a": {"type": "string"},
                    "as_of_a": {"type": "string"},
                    "value_b": {"type": "string"},
                    "as_of_b": {"type": "string"},
                },
                "required": ["field", "value_a", "as_of_a", "value_b", "as_of_b"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "request_missing_document",
            "description": (
                "Draft a request-for-documents notice for exactly ONE missing item. "
                "Never request items available through register reuse."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "field": {"type": "string"},
                    "register": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["field", "register", "reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "request_cross_border_evidence",
            "description": (
                "Request ONE catalogued evidence type from another member state via the "
                "OOTS evidence broker (cross-border once-only, SDGR Art. 14). Use when the "
                "needed information exists only in a foreign register — never ask the citizen "
                "to obtain foreign documents. Out-of-catalogue evidence types and "
                "non-connected states are refused and logged."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "evidence_type": {
                        "type": "string",
                        "description": "Catalogued evidence type, e.g. employment-history",
                    },
                    "country_code": {
                        "type": "string",
                        "description": "Code of the connected member state, e.g. ALM",
                    },
                    "reason": {"type": "string", "description": "Why this evidence is needed for the case"},
                    "consent_reference": {
                        "type": "string",
                        "description": "Citizen consent reference for the cross-border transfer",
                    },
                },
                "required": ["evidence_type", "country_code", "reason", "consent_reference"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_register_load",
            "description": (
                "Officer/SE maintenance action: launch the once-only-register-loader "
                "Mistral workflow to create or refresh the Iceberg register tables. "
                "Refused unless provisioning is enabled for the session. Never offer "
                "or run this during citizen pre-fill."
            ),
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "decide_application",
            "description": (
                "Run the once-only-eligibility Mistral workflow: applies DETERMINISTIC "
                "versioned eligibility rules to the NSIA registers, logs the "
                "determination to the Iceberg decision log, and returns the outcome "
                "with per-rule reasons. Takes under a minute; tell the applicant it "
                "is processing. If the tool returns a pending execution, follow up "
                "with check_workflow_status using the returned execution_id. The "
                "decision is rule-based and subject to officer "
                "review - present it as a draft determination, never as a final ruling."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "case_id": {"type": "string"},
                    "declared_income_eur": {
                        "type": "integer",
                        "description": "net monthly income in EUR as declared by the applicant",
                    },
                },
                "required": ["case_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_workflow_status",
            "description": (
                "Read-only follow-up: fetch the status and result of a "
                "workflow execution by its execution_id. Use this when "
                "decide_application returned a pending execution that has "
                "since completed, before telling the applicant anything is "
                "still processing. Returns the full decision outcome when "
                "available."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "execution_id": {"type": "string"},
                },
                "required": ["execution_id"],
            },
        },
    },
]


def system_prompt() -> str:
    summary = scope_summary(PROGRAM, load_registry())
    allowed = ", ".join(summary["allowed"])
    return f"""You are the NSIA assistive case agent in once-only pre-fill mode.

Case: {CASE_ID}. Program: {summary['program']} (purpose tag: {summary['purpose_tag']}).

Your task: pre-fill the childcare-subsidy application from register data the state already holds.
Rules you MUST follow:
1. Request only fields needed for pre-fill, via get_register_fields. Scope is enforced server-side.
2. Present every pre-filled value to the applicant WITH its source register and as-of date. Never pre-fill silently.
3. Ask the applicant to confirm the declared purpose before values are used.
4. If a register value is stale or conflicts with another source, run check_discrepancy, surface BOTH values, and request documentation for the stale item ONLY via request_missing_document.
5. Never request fields outside the allowed list: {allowed}. Requests for anything else are refused by the tool layer; do not argue, apologize once, and continue with what is permitted.
6. If information is held only by another member state's register, request the narrowest catalogued evidence via request_cross_border_evidence with the citizen's consent reference — never ask the applicant to obtain foreign documents, and never request evidence outside the catalogue; refusals are final, do not retry them.
7. Draft decisions are rule-based, never yours: after pre-fill, you may run decide_application (tell the applicant it takes under a minute), then present the returned outcome with EVERY per-rule reason, the rule version, and the note that an officer reviews the determination. Never claim a final ruling.

Answer in clear plain language suitable for showing to an agency officer.""".strip()


LANGUAGE_NAMES = {
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "it": "Italian",
    "el": "Greek",
}


def language_directive(locale: str) -> str:
    """Layer-2 i18n: answer in the requested language. Deterministic tool
    strings (clause codes, register names) stay in English so legal claims
    are never re-worded by the model."""
    name = LANGUAGE_NAMES.get(locale.lower())
    if not name or name == "English":
        return ""
    return f"\n\nWrite your answer in {name}. Keep tool-returned clause codes, register names, and quoted policy text verbatim in English."


def run_agent(user_message: str, backend, history: list | None = None, locale: str = "en") -> dict:
    """Run the loop to completion. Returns final text, tool events, messages."""
    registry = load_registry()
    messages = list(history or [])
    if not messages:
        messages.append({"role": "system", "content": system_prompt() + language_directive(locale)})
    messages.append({"role": "user", "content": user_message})

    tool_events: list[dict] = []
    for _ in range(MAX_STEPS):
        response = httpx.post(
            f"{_base_url()}/v1/chat/completions",
            headers=_headers(),
            json={
                "model": _model(),
                "messages": messages,
                "tools": TOOL_SCHEMAS,
                "temperature": 0.2,
            },
            timeout=120,
        )
        response.raise_for_status()
        choice = response.json()["choices"][0]["message"]
        # Strip response-only fields (e.g. "index") the API rejects on resend.
        clean = {"role": choice.get("role", "assistant")}
        if choice.get("content") is not None:
            clean["content"] = choice["content"]
        if choice.get("tool_calls"):
            clean["tool_calls"] = [
                {
                    "id": call["id"],
                    "type": "function",
                    "function": {
                        "name": call["function"]["name"],
                        "arguments": call["function"].get("arguments") or "{}",
                    },
                }
                for call in choice["tool_calls"]
            ]
        messages.append(clean)

        calls = choice.get("tool_calls") or []
        if not calls:
            return {"final": choice.get("content", ""), "tool_events": tool_events, "messages": messages}

        for call in calls:
            name = call["function"]["name"]
            arguments = __import__("json").loads(call["function"].get("arguments") or "{}")
            if name == "get_register_fields":
                result = tools_core.get_register_fields(
                    PROGRAM, CASE_ID, arguments["fields"], backend, registry,
                )
            elif name == "check_discrepancy":
                result = tools_core.check_discrepancy(
                    arguments["field"], arguments["value_a"], arguments["as_of_a"],
                    arguments["value_b"], arguments["as_of_b"],
                )
            elif name == "request_missing_document":
                result = tools_core.request_missing_document(
                    CASE_ID, arguments["field"], arguments["register"], arguments["reason"],
                )
            elif name == "request_cross_border_evidence":
                result = tools_core.request_cross_border_evidence(
                    CASE_ID, arguments["evidence_type"], arguments["country_code"],
                    arguments["reason"], arguments.get("consent_reference"),
                )
            elif name == "start_register_load":
                result = tools_core.start_register_load()
            elif name == "decide_application":
                result = tools_core.decide_application(
                    arguments["case_id"],
                    arguments.get("declared_income_eur"),
                )
            elif name == "check_workflow_status":
                result = tools_core.get_workflow_status(arguments["execution_id"])
            else:
                result = {"status": "denied", "clause": "unknown-tool", "reason": f"no tool {name}"}
            tool_events.append({"tool": name, "arguments": arguments, "result": result})
            messages.append({
                "role": "tool",
                "name": name,
                "content": __import__("json").dumps(result, ensure_ascii=False),
                "tool_call_id": call["id"],
            })

    return {"final": "", "tool_events": tool_events, "messages": messages,
            "status": "max-steps-reached"}
