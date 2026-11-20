# Learning path (about 6 weeks, 6-8 hours a week)

The goal is not just a working repo. It's being able to explain every design choice and extend it live in
an interview. For each week: read the listed code, do the exercise without AI first, then use Claude to
review your version.

## Week 1: MCP fundamentals
- Read the spec overview at modelcontextprotocol.io: hosts, clients, servers; tools vs resources vs prompts;
  the initialize handshake; JSON-RPC messages.
- Run the server under MCP Inspector. Call every tool, read both resources, render both prompts.
- **Exercise:** add a `get_trace(trace_id)` tool that returns every log line for one trace. Add a test.

## Week 2: The host and the agent loop
- Read `host/agent.py` line by line. Draw the message flow for one tool call.
- Run real triage on all four incidents. Read the transcripts: where did the model waste calls?
- **Exercise:** add a `--transcript out.json` flag that saves every message; add a token budget that stops
  the loop when exceeded.

## Week 3: Skills and prompt/tool design
- Read `skills/incident-triage/SKILL.md`. Run evals with and without `--skill`.
- **Exercise:** improve one tool description or the skill until the eval average goes up. Write down what
  changed and why. That write-up is interview gold.

## Week 4: Real data sources
- Replace `core.load_logs()` with a CloudWatch Logs Insights backend (`boto3` `start_query`/`get_query_results`)
  behind the same function signature. Keep the file backend for tests.
- **Exercise:** add a Confluence or Jira search tool reusing what you built for the Confluence→Salesforce migration.

## Week 5: Deploy and secure
- Stage 1 and 2 in `docs/AWS_DEPLOY.md`: EC2 + HTTPS, then Cognito OAuth with a `TokenVerifier`.
- **Exercise:** per-tool authorization from token scopes; structured audit log of every tool call
  (who, tool, args hash, result status) shipped to CloudWatch.

## Week 6: Polish for job applications
- Push to a public GitHub repo with a clean README, architecture diagram and a 3-minute demo video
  (Loom/YouTube): problem → live triage → eval results → AWS deployment.
- Write a one-page case study: "From 1,500 log lines to root cause in 6 tool calls."

## Stretch goals (pick what matches the job posting)
- **Elicitation:** have `write_incident_report` ask the user to confirm severity via `ctx.elicit()`.
- **Embeddings search:** replace the TF-IDF KB search with embeddings + a vector store (pgvector, Chroma).
- **TypeScript port:** rewrite the server with the TypeScript SDK; many FDE teams use both languages.
- **Observability:** OpenTelemetry traces per tool call (the SDK has OTel hooks).
- **Multi-server host:** connect the host to two servers at once (this one + the official filesystem server).

## Interview talking points (forward-deployed / AI engineer roles)
1. "I design tools for the model's context window": summarize first, paginate, flag truncation.
2. "Errors are a UX for the model": ToolError vs hidden crashes.
3. "I can deploy it the way an enterprise needs": container, TLS, OAuth with their IdP, audit logs, least privilege.
4. "I measure it": evals with and without the skill, and the improvement I got.
5. "I bring the domain": 15+ years of contact-center platforms, SSO and production triage, now packaged
   as tools an AI agent can use.
