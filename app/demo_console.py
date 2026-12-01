"""Once-Only Demo Console - Streamlit application (CML AMP application).

Tabs:
- Environment: deployment connectivity and configuration check
- Library: register documents and indexing status
- Scope registry: what the agent may and may not retrieve (the enforcement core)
- Agent console: live once-only agent with tool events and audit trail
- Runbook: demo beats and SE notes
"""

import os
import sys
from pathlib import Path

import streamlit as st

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))

import libraries_api as api  # noqa: E402
import workflows_api  # noqa: E402
import workflow_registrar  # noqa: E402
from once_only import agent, audit, registry, tools_core  # noqa: E402

# Keep the Mistral workflow live: a background supervisor thread checks
# worker liveness every 60s and restarts the worker when needed. Idempotent
# across Streamlit reruns; also self-heals on tab render (see Environment).
workflow_registrar.start_supervisor()

RUNBOOK = REPO_ROOT / "docs" / "demo-runbook.md"

st.set_page_config(page_title="Once-Only Demo", page_icon=None, layout="wide")
st.title("Once-Only Principle - Governed Agent Demo")
st.caption("The agent reasons, the policy decides, the platform proves it.")


def _load_env_fallback() -> None:
    if (REPO_ROOT / ".env").is_file():
        for line in (REPO_ROOT / ".env").read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                os.environ.setdefault(key.strip(), value.strip())


_load_env_fallback()

DEMO_LIBRARY = os.environ.get("DEMO_LIBRARY_NAME") or "Public Sector Use Cases"
MODEL = os.environ.get("MISTRAL_MODEL") or "mistral-medium-latest"
CONFIGURED = bool(os.environ.get("MISTRAL_BASE_URL")) and bool(os.environ.get("MISTRAL_API_KEY"))

tabs = st.tabs(["Environment", "Library", "Scope registry", "Agent console", "Runbook"])

with tabs[0]:
    st.subheader("Deployment connectivity")
    _cfg_rows = [
        {"Setting": "MISTRAL_BASE_URL", "Value": os.environ.get("MISTRAL_BASE_URL", "MISSING"),
         "Status": "OK" if os.environ.get("MISTRAL_BASE_URL") else "MISSING"},
        {"Setting": "MISTRAL_API_KEY", "Value": "(configured)" if os.environ.get("MISTRAL_API_KEY") else "MISSING",
         "Status": "OK" if os.environ.get("MISTRAL_API_KEY") else "MISSING"},
        {"Setting": "MISTRAL_MODEL", "Value": MODEL, "Status": "OK"},
        {"Setting": "DEMO_LIBRARY_NAME", "Value": DEMO_LIBRARY, "Status": "OK"},
    ]
    st.dataframe(_cfg_rows, use_container_width=True, hide_index=True)
    if CONFIGURED:
        try:
            st.success(f"Connectivity OK - {len(api.list_libraries())} libraries visible to this key.")
        except Exception as error:  # noqa: BLE001
            st.error(f"Cannot reach the deployment: {str(error)[:300]}")
    else:
        st.warning("Set MISTRAL_BASE_URL and MISTRAL_API_KEY (AMP install or repo .env).")

    st.subheader("Platform status")
    reg_status = workflow_registrar.registration_status()
    state = workflow_registrar.current_state()
    phase = state.get("phase", "idle")
    m1, m2, m3 = st.columns(3)
    m1.metric("Workflow state", reg_status["state"])
    m2.metric("Worker phase", phase)
    m3.metric("Key", "configured" if os.environ.get("MISTRAL_API_KEY") else "MISSING")
    if reg_status["state"] == "active":
        st.success(f"Workflow '{workflow_registrar.WORKFLOW_NAME}' is registered and live (worker polling).")
    elif reg_status["state"] == "registered":
        # Deployment exists but no worker is polling it: executions would 404.
        # Self-heal by starting the worker in this session right away.
        if phase != "starting":
            workflow_registrar.auto_register_if_needed(force=True)
            st.info("Workflow is registered, but no worker was polling it. Starting the worker in this session now - executions work once it connects (usually under a minute).")
        else:
            st.info("Worker is connecting to the platform. Executions work once the deployment reports an active worker.")
    elif phase == "starting":
        st.info("Registration in progress: the worker SDK is connecting to the platform. The workflow becomes executable once the deployment is live - typically under a minute.")
    elif phase == "failed":
        st.error(f"Automatic registration failed: {state.get('error', 'see log')}")
    else:
        st.warning(f"Workflow not registered: {reg_status['detail']}")
    if reg_status["state"] != "active" and phase != "starting":
        if st.button("Register workflow now (start worker)"):
            workflow_registrar.auto_register_if_needed(force=True)
            st.rerun()
    if workflow_registrar.LOG_PATH.is_file():
        with st.expander("Registration log (outputs/workflow_registration.log)"):
            st.code(workflow_registrar.LOG_PATH.read_text()[-3000:] or "(empty)")
    if workflow_registrar.WORKER_LOG_PATH.is_file():
        with st.expander("Worker process log (outputs/worker_process.log) - check here if the worker exits with code 1"):
            st.code(workflow_registrar.WORKER_LOG_PATH.read_text()[-4000:] or "(empty)")

    st.subheader("Configure (large entry forms)")
    st.caption("Paste long values here - the AMP install dialog input is single-line and platform-fixed. Saved to the repo .env (gitignored) and picked up on reload.")
    _EDITABLE_ENV = {
        "MISTRAL_BASE_URL": 72,
        "MISTRAL_API_KEY": 72,
        "MISTRAL_MODEL": 68,
        "DEMO_LIBRARY_NAME": 68,
        "ONCE_ONLY_BACKEND": 68,
        "ONCE_ONLY_HS2_JDBC_URL": 110,
        "ONCE_ONLY_HS2_JWT": 140,
        "ONCE_ONLY_HS2_PASSWORD": 110,
        "ONCE_ONLY_OPS_URL": 72,
    }
    edits = {}
    for name, height in _EDITABLE_ENV.items():
        edits[name] = st.text_area(
            name, value=os.environ.get(name, ""), height=height, key=f"env_{name}",
        )
    if st.button("Save configuration to .env"):
        env_path = REPO_ROOT / ".env"
        existing = {}
        if env_path.is_file():
            for line in env_path.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, _, value = line.partition("=")
                    existing[key.strip()] = value.strip()
        existing.update({k: v for k, v in edits.items() if v != ""})
        env_path.write_text("\n".join(f"{k}={v}" for k, v in sorted(existing.items())) + "\n")
        # Apply to the live session too: project env vars (captured at boot)
        # always beat the .env fallback, so writing .env alone never changes
        # what the running app actually uses.
        for name, value in edits.items():
            if value.strip():
                os.environ[name] = value.strip()
        st.success(f"Saved {len(edits)} entries to .env and applied them to this session - reloading...")
        st.rerun()

    st.subheader("Key status")
    import key_doctor

    if st.button("Run key doctor"):
        report = key_doctor.diagnose(quiet=True)
        st.write(f"Key fingerprint: `{report['key_fingerprint']}`")
        st.write(f"Key source: {report['key_source']}")
        probe = report["probe"]
        if probe["ok"]:
            st.success(f"Deployment accepts this key (HTTP 200).")
        elif probe["status"] == 401:
            st.error(f"Key REJECTED (HTTP 401). {report['fix']}")
        else:
            st.warning(f"Probe: HTTP {probe['status']} - {probe['detail']}. {report['fix']}")

    st.subheader("Phase 2 registers (Mistral workflow loader)")
    st.caption(
        "Launches the once-only-register-loader workflow, which creates the "
        "nsia_registers Iceberg tables and seeds the NSIA rows on HiveServer2. "
        "Idempotent. Note: the CDW JWT travels in the workflow input - prefer a "
        "short-lived token."
    )
    jdbc = os.environ.get("ONCE_ONLY_HS2_JDBC_URL", "")
    jwt = (os.environ.get("ONCE_ONLY_HS2_JWT") or os.environ.get("ONCE_ONLY_HS2_PASSWORD") or "").strip()
    reg_db = os.environ.get("ONCE_ONLY_HS2_DATABASE", "nsia_registers")
    if not jdbc:
        st.info("Set ONCE_ONLY_HS2_JDBC_URL (Environment table above) to enable provisioning.")
    elif not jwt:
        st.info("Set ONCE_ONLY_HS2_JWT to enable provisioning.")
    else:
        if st.button("Load register data (launch workflow)"):
            try:
                execution = workflows_api.execute_workflow(
                    "once-only-register-loader",
                    {"jdbc_url": jdbc, "jwt": jwt, "database": reg_db},
                )
                st.session_state["loader_execution"] = execution
                st.success(f"Workflow launched: execution {execution.get('execution_id')}")
            except Exception as error:  # noqa: BLE001
                st.error(f"Workflow launch failed: {str(error)[:300]}")
        execution_state = st.session_state.get("loader_execution")
        if execution_state:
            execution_id = execution_state.get("execution_id")
            st.markdown(f"Execution: `{execution_id}` - status: **{execution_state.get('status', '?')}**")
            if st.button("Check status"):
                try:
                    st.session_state["loader_execution"] = workflows_api.get_execution(execution_id)
                    st.rerun()
                except Exception as error:  # noqa: BLE001
                    st.error(f"Status check failed: {str(error)[:300]}")
            loader_result = execution_state.get("result")
            if execution_state.get("status") in ("SUCCEEDED", "COMPLETED") and isinstance(loader_result, dict):
                verification = loader_result.get("verification_rows", {})
                if verification:
                    st.dataframe(
                        [{"Register table": table, "Rows": rows} for table, rows in verification.items()],
                        use_container_width=True, hide_index=True,
                    )
                seeded = loader_result.get("seeded", [])
                if seeded:
                    st.caption(f"Seeded this run: {', '.join(seeded)}")
                st.caption(f"Database: {loader_result.get('database')} - idempotent run, safe to repeat.")
            if st.button("Show result JSON"):
                st.json(execution_state)

    st.subheader("Phase 3 eligibility decision (Mistral workflow)")
    st.caption(
        "Launches the once-only-eligibility workflow: reads the NSIA registers, "
        "applies deterministic versioned rules (never an LLM), appends the "
        "determination to nsia_register_decisions, and returns the outcome with "
        "per-rule reasons. Usually under a minute; the first run after a "
        "fresh workflow registration can take a few minutes while platform "
        "workers pick up the latest code."
    )
    dec_case = st.text_input("Case ID", value="NSIA-CS-2026-0512", key="dec_case_id")
    dec_income = st.text_input(
        "Declared net monthly income (EUR, optional)", value="", key="dec_income"
    )
    dec_db = os.environ.get("ONCE_ONLY_HS2_DATABASE", "nsia_registers")
    dec_jdbc = os.environ.get("ONCE_ONLY_HS2_JDBC_URL", "")
    dec_jwt = (os.environ.get("ONCE_ONLY_HS2_JWT") or os.environ.get("ONCE_ONLY_HS2_PASSWORD") or "").strip()
    if not dec_jdbc or not dec_jwt:
        st.info("Set ONCE_ONLY_HS2_JDBC_URL and ONCE_ONLY_HS2_JWT (Environment table above) to enable the decision workflow.")
    elif st.button("Run eligibility decision (launch workflow)"):
        try:
            payload = {
                "jdbc_url": dec_jdbc,
                "jwt": dec_jwt,
                "case_id": dec_case.strip(),
                "database": dec_db,
            }
            if dec_income.strip():
                payload["declared_income_eur"] = int(dec_income.strip())
            execution = workflows_api.execute_workflow("once-only-eligibility", payload)
            st.session_state["decision_execution"] = execution
            st.success(f"Workflow launched: execution {execution.get('execution_id')}")
        except Exception as error:  # noqa: BLE001
            st.error(f"Workflow launch failed: {str(error)[:300]}")
    dec_state = st.session_state.get("decision_execution")
    if dec_state:
        dec_id = dec_state.get("execution_id")
        st.markdown(f"Execution: `{dec_id}` - status: **{dec_state.get('status', '?')}**")
        if st.button("Check decision status"):
            try:
                st.session_state["decision_execution"] = workflows_api.get_execution(dec_id)
                st.rerun()
            except Exception as error:  # noqa: BLE001
                st.error(f"Status check failed: {str(error)[:300]}")
        dec_result = dec_state.get("result")
        if dec_state.get("status") in ("SUCCEEDED", "COMPLETED") and isinstance(dec_result, dict):
            verdict = dec_result.get("decision", "?")
            facts = dec_result.get("facts", {})
            f1, f2, f3, f4 = st.columns(4)
            f1.metric("Determination", verdict)
            f2.metric("Register income", f"EUR {facts.get('register_income_eur', '-')}" if facts.get("register_income_eur") else "-")
            f3.metric("Declared income", f"EUR {facts.get('declared_income_eur', '-')}" if facts.get("declared_income_eur") is not None else "-")
            f4.metric("Rule version", dec_result.get("rule_version", "-"))

            reasons = dec_result.get("reasons", {})
            rule_rows = []
            outcome_rank = {"passed": 0, "conditions": 1, "failures": 2}
            outcome_label = {"passed": "PASS", "conditions": "CONDITION", "failures": "FAIL"}
            for bucket in ("passed", "conditions", "failures"):
                for item in reasons.get(bucket, []):
                    rule, _, detail = item.partition(": ")
                    rule_rows.append({
                        "Rule": rule, "Outcome": outcome_label[bucket],
                        "Detail": detail, "_rank": outcome_rank[bucket],
                    })
            rule_rows.sort(key=lambda r: r["_rank"])
            st.dataframe(
                [{k: v for k, v in row.items() if not k.startswith("_")} for row in rule_rows],
                use_container_width=True, hide_index=True,
            )
            import pandas as pd
            counts = pd.DataFrame({
                "Outcome": ["Passed", "Conditions", "Failures"],
                "Rules": [len(reasons.get("passed", [])),
                          len(reasons.get("conditions", [])),
                          len(reasons.get("failures", []))],
            }).set_index("Outcome")
            if counts["Rules"].sum() > 0:
                st.bar_chart(counts)
            st.caption(f"Appended to {dec_result.get('decision_log')} at {dec_result.get('decided_at')}")
        elif dec_result is not None:
            if st.button("Show decision result JSON", key="show_dec_json"):
                st.json(dec_result)

with tabs[1]:
    st.subheader(f"Library: {DEMO_LIBRARY}")
    if CONFIGURED:
        try:
            library = api.find_library_by_name(DEMO_LIBRARY)
            if library is None:
                st.info("Library not found - run the 'Upload kit to library' install session.")
            else:
                documents = list(api.list_documents(library["id"]))
                if documents:
                    doc_rows = [{
                        "Document": doc.get("name"),
                        "Status": doc.get("processing_status", "?"),
                    } for doc in documents]
                    st.dataframe(doc_rows, use_container_width=True, hide_index=True)
                    import pandas as pd
                    status_counts = pd.DataFrame(doc_rows)["Status"].value_counts()
                    st.bar_chart(status_counts)
                else:
                    st.info("Library exists but has no documents yet.")
        except Exception as error:  # noqa: BLE001
            st.error(f"Library listing failed: {str(error)[:300]}")
    else:
        st.info("Configure the deployment to inspect the library.")

with tabs[2]:
    st.subheader("Once-only field reuse scope")
    summary = registry.scope_summary("childcare-subsidy-2026")
    s1, s2, s3 = st.columns(3)
    s1.metric("Registry version", summary["registry_version"])
    s2.metric("Allowed fields", len(summary["allowed"]))
    s3.metric("Denied domains", len(summary["denied_domains"]))
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**Allowed fields** (pre-fillable from registers)")
        allowed_rows = []
        for f in summary["allowed"]:
            decision = registry.is_allowed("childcare-subsidy-2026", f)
            allowed_rows.append({"Field": f, "Source register": decision.source.register})
        st.dataframe(allowed_rows, use_container_width=True, hide_index=True)
    with col2:
        st.markdown("**Denied domains** (typed refusal, logged)")
        st.dataframe(
            [{"Denied domain": f"{domain}*"} for domain in summary["denied_domains"]],
            use_container_width=True, hide_index=True,
        )
    st.info("These decisions are enforced in tool code (tools/once_only/registry.py), not in the prompt. The model can ask; only the registry decides.")

with tabs[3]:
    st.subheader("Once-only agent")
    if not CONFIGURED:
        st.warning("Configure MISTRAL_BASE_URL and MISTRAL_API_KEY to enable the agent.")
    else:
        backend = None
        try:
            if os.environ.get("ONCE_ONLY_BACKEND", "library").lower() == "sql":
                backend = tools_core.SqlBackend()
                st.info(f"SQL backend: {backend.host}:{backend.port}/{backend.database}")
            else:
                library = api.find_library_by_name(DEMO_LIBRARY)
                if library:
                    backend = tools_core.LibraryBackend(library["id"])
        except Exception as error:  # noqa: BLE001
            st.error(f"Backend init failed: {str(error)[:200]}")

        if "chat" not in st.session_state:
            st.session_state.chat = []

        for message in st.session_state.chat:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])
                if message.get("tool_events"):
                    with st.expander("Tool events (enforcement + audit)"):
                        for event in message["tool_events"]:
                            st.json(event)

        with st.expander("Audit trail (append-only, audited tool attempts)"):
            events = audit.tail(100)
            if events:
                st.dataframe([{
                    "Time": event.get("ts", ""),
                    "Actor": event.get("actor", ""),
                    "Action": event.get("action", ""),
                    "Case": event.get("case_id") or "-",
                    "Outcome": event.get("outcome", ""),
                    "Clause": event.get("clause") or "-",
                } for event in reversed(events)],
                    use_container_width=True, hide_index=True)
            else:
                st.caption("No audited events yet in this session.")

        with st.form("utterance_form", clear_on_submit=True):
            prompt = st.text_area(
                "Citizen or officer utterance",
                height=160,
                placeholder="e.g. Pre-fill my childcare subsidy application, then explain what you could not use and why.",
            )
            col_send, col_pad = st.columns([1, 4])
            send_clicked = col_send.form_submit_button(
                "Send to agent", type="primary", disabled=not CONFIGURED
            )
        col_reset, _ = st.columns([2, 5])
        if send_clicked:
            if not prompt.strip():
                st.warning("Enter an utterance first.")
            else:
                st.session_state.chat.append({"role": "user", "content": prompt})
                with st.chat_message("user"):
                    st.markdown(prompt)
                with st.chat_message("assistant"):
                    with st.spinner("Agent running with governed tools..."):
                        try:
                            history = [m for m in st.session_state.get("_history", [])]
                            outcome = agent.run_agent(prompt, backend, history=history)
                            st.markdown(outcome["final"] or "(no content returned)")
                            if outcome["tool_events"]:
                                with st.expander("Tool events (enforcement + audit)"):
                                    for event in outcome["tool_events"]:
                                        st.json(event)
                            st.session_state.chat.append({
                                "role": "assistant", "content": outcome["final"],
                                "tool_events": outcome["tool_events"],
                            })
                            st.session_state["_history"] = outcome["messages"]
                        except Exception as error:  # noqa: BLE001
                            st.error(f"Agent run failed: {str(error)[:300]}")
        if col_reset.button("Reset conversation and audit trail"):
            st.session_state.chat = []
            st.session_state["_history"] = []
            audit.reset()
            st.rerun()

with tabs[4]:
    st.subheader("Demo runbook")
    if RUNBOOK.is_file():
        st.markdown(RUNBOOK.read_text())
    else:
        st.info("docs/demo-runbook.md not found.")
