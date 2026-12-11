# AI Gateway — Foundation

## Scope

`core/ai/` provides provider-neutral request and response contracts, a central
gateway, and a local Ollama adapter. `ApplicationContext` composes the gateway
with the persisted runtime configuration. This foundation does not add
specialized agents, an agent orchestrator, external provider implementations,
or external-consent UI in the desktop application.

The legacy agent implementations in `core/agent_runtime.py` and
`core/agents.py` remain in the repository but are not instantiated by the
`app.main() -> ApplicationContext -> MainWindow` startup path in this
implementation branch. They
must not be reintroduced into new workflows; any future migration or removal
requires a reference audit and regression tests.

## Provider and configuration boundary

`RuntimeConfig.ai_provider_id` selects a registered provider and
`RuntimeConfig.ai_model` selects its model. Version-1 configuration is upgraded
to version 2 with `ollama` selected and no model preselected. The Ollama adapter
connects only to `127.0.0.1`, disables proxy use and HTTP redirects, and bounds
request/response sizes and request timeout. Redirects are rejected so a local
service cannot redirect prompt-bearing requests to another host.

The installed-model catalog uses only the fixed local GET endpoint
`http://127.0.0.1:11434/api/tags`. It sends no user content, ignores environment
proxies, blocks redirects, uses a 5-second timeout, and accepts at most 64 KiB
and 256 model entries. The JSON response and every model identifier are
validated before the catalog is shown. Settings performs discovery on a worker
thread; discovery is disabled when local AI is disabled or another provider is selected. Manual analysis remains available if Ollama is offline.

External providers are disabled by default. Enabling them in configuration is
not sufficient to send data: every external call also requires an injected
`ExternalAuthorizer`. It receives a new `ExternalTransfer` for each operation,
including the provider, purpose, exact message data, model, and a data digest.
Approvals are not stored or reused. No external provider is registered by the
application composition yet.

## Validation and privacy

Structured requests require a caller-supplied typed parser. The Gateway accepts
only a JSON object, rejects duplicate keys and non-finite constants, and fails
the operation when the parser rejects the schema. Model output remains
untrusted data; the Gateway does not execute output or expose file, database,
configuration, or system-command tools.

Logs contain only an operation ID, provider ID, and error type. Prompts,
responses, model identifiers, transfer descriptors, and provider exception
details are not logged. Input and output limits reject oversized content
without truncation.

Cancellation is cooperative: it is checked before dispatch and after the
provider returns, and providers receive the cancellation token. The current
blocking Ollama HTTP transport cannot interrupt an in-flight generation; its
socket timeout bounds that wait.

The Gateway is not imported by analytics modules. Deterministic calculations,
independent audit, and reportability are unchanged. Integration with agents and
the desktop consent UI is a follow-up phase.

The result of the deep audit is maintained in
[AI_GATEWAY_AUDIT.md](AI_GATEWAY_AUDIT.md). It records the active agent runtime
integration gap and the parser/configuration boundary findings corrected after
the audit.

## AI-assisted analysis planning

The modern Analysis workspace now uses `AIAnalysisPlanner`, composed with the
same `AIGateway` instance in `ApplicationContext`. The planner proposes a
strictly typed `AIAnalysisPlan`; it does not calculate metrics, run filters,
write reports, or change application data. A user must review and approve an
executable proposal before it is converted to the existing `AnalysisRequest`
and passed to `AnalysisWorkflow`. The analytics engine and independent audit
remain deterministic and unchanged. Manual analysis remains available when AI
is unavailable or not configured.

The Gateway receives the business request plus bounded source metadata:
confirmed column IDs, labels, semantic mappings, aggregate profile counts,
source format, and catalogued capabilities. It does not receive source rows,
example values, the source path, or source hash. The user's business request is
still prompt content and should not include information they do not want sent
to the configured provider. External calls remain disabled unless a real
per-operation authorizer approves the exact transfer; no external provider or
consent UI is registered in the current application.

The capability catalog is the source of truth for execution status, contracts,
validation requirements, supported operations, and independent-audit status.
Grouping, basic aggregations, typed filters, grand totals, table visualization,
and fixed report structure are available. Period grouping, temporal
comparisons, charts, and custom report structures can be proposed but are
blocked from execution. Multiple-dataset joins are unsupported. A fixed
structure report consumes reportable BI data, but its rendered artifact does
not have a separate independent audit of its own.

The planner rejects unknown or duplicate keys, unknown column references,
unsupported operations, mismatched semantic types, invalid ISO dates, and
references omitted from the selected columns. Temporal comparisons require a
date column and two explicit complete periods. Ambiguities should be returned
as clarification questions, which prevent approval. The model cannot enable a
blocked capability, execute code, or access files, the database, or the
operating system.

The local model name is selected in Settings through `RuntimeConfig.ai_model`.
Settings validates its identifier format and can asynchronously discover
installed local models through the bounded catalog endpoint. Ollama generation
requests use the existing bounded local transport. Cancellation is cooperative
and cannot interrupt an HTTP request already blocked in the current transport.
