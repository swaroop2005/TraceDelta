# AI-Assistance Disclosure

This submission was built with AI assistance, as encouraged by the "Agents of
SigNoz" hackathon.

- **Tools used:** Claude Code (Anthropic) as a pair-programming agent for
  scaffolding, implementation, tests, and documentation.
- **Human direction:** Product scope, architecture decisions, the SigNoz/Foundry
  integration strategy, the trust/redaction model, and all acceptance criteria
  were human-specified in a written product blueprint (kept private). The AI agent
  implemented against that blueprint and the hackathon rules.
- **What is original:** All application code in `tracedelta/`, `demo/`, `scripts/`,
  the test suite, the web workspace, and the deployment wiring were written for
  this project.
- **Third-party components:** SigNoz, the SigNoz MCP server, and SigNoz Foundry
  (`casting.yaml` / `casting.yaml.lock` are forged by `foundryctl`) are used as
  external, unmodified dependencies under their respective licenses.
- **Telemetry honesty:** Token-savings figures are labelled **estimates**;
  provider invoices remain the billing source of truth. The demo's default backend
  is a deterministic fixture reproducing the payment-timeout incident; it is
  clearly identified as a fixture and does not claim to be live production data.

No fabricated benchmarks, reviews, or third-party endorsements are included.
