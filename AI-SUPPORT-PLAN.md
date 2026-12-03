# AI Support Assistant on the Shop — Course Companion Plan

**Status:** planning document only; implementation has not started.
**Depends on:** [`SHOP-PLAN.md`](SHOP-PLAN.md) and its phase gates.
**Purpose:** apply concepts from the Forward Deployed Engineer course to a separate AI assistant that
works with the e-commerce shop.

This assistant is a later project, not part of the shop application. The shop is the source of truth for
products, orders, payments, and refund decisions. The assistant reads through the shop API, may submit a
customer-confirmed refund request, and never approves or executes a refund.

## Purpose and approach

> **Course alignment:** this plan follows the course's own sequence. `COURSE-ALIGNMENT.md` maps each of the
> course's eight product briefs (harness, durable, swarm, improve, secure, context, runtime, copilot) onto the
> shop, and records what carries, what does not, and why. Read it alongside this file; where the two disagree,
> that document explains the deviation.

Build an order-support assistant that answers product and order questions, proposes refunds for admin
approval, and has an evaluation set, traces, guardrails, and a deployment. The MVP integration is **API-only
with status polling**; event consumption is a later extension, not part of this plan. The assistant does not
change shop code except for the explicitly listed integration fields/endpoints in `SHOP-PLAN.md`.

The course builds its own project, **UnderCover** (an insurance-claims agent). Follow its lectures and labs
there, then independently implement the learned patterns in the shop assistant. The assistant is the
portfolio piece; UnderCover is the worked example. Do not copy course code into the public assistant repo.
Check UnderCover's license before publishing anything derived from it.

This is a sandbox. Evaluation cases are hand-built or synthetic, and results must be labelled that way —
never presented as customer validation.

## Repository boundary

- `shop-assistant`: separate, public repo written by the learner and their agent. Reimplement patterns;
  do not copy course code.
- `UnderCover`: course repository, kept local for labs.
- `FastAPI-Learn`: the shop source of truth. The AI service calls its API; it does not share the shop's
  database or receive admin credentials.

## Shop readiness gates

| Course week | Shop must have | If not ready |
|---|---|---|
| Week 1 | Phase 1 catalogue and seed data. Order tools only once Phase 3 read endpoints exist. | Product questions only; add order tools when those endpoints land. |
| Week 2 | Phase 3 order state machine and Phase 4 refund request/approval flow. | Do evaluation and retrieval first; defer durable approval until refunds exist. |
| Week 3 | Phase 5 seed data, security pass and CI. | Work on guardrails/deployment against the shop's current state; do not fake missing data. |

**The shop plan's phase gates win.** If the shop is behind, pause the course project at a day boundary.

## Shop ↔ assistant integration contract

This contract must be implemented and tested before the first order-support tool.

| Question | MVP decision | Boundary |
|---|---|---|
| Who is the assistant when it calls the shop? | No service account. It forwards the caller's own token: customer's token in customer chat, admin's token for the admin copilot. | Assistant stores no shop credentials. Bearer token stays in request/tool context only; it never enters the model prompt, application logs, or Langfuse traces. Redact it from traces; test that no token appears in them. |
| What may it read? | Customer chat: products, that customer's own orders, and their refund requests. Admin copilot: read-only endpoints. | Enforce both through shop authorization and a fixed assistant tool allow-list. No approve, reject, ship, cancel, or stock tool. Admin copilot's allow-list is read-only despite using the admin caller's token. |
| How does a refund proposal enter the shop? | Call existing `POST /orders/{id}/refund-requests` with the customer's token and an `Idempotency-Key`. Shop stores `source`, assistant `rationale`, and the unique idempotency key. | `source` is informational, not an authorization boundary. Assistant may create a request only after the customer explicitly confirms a summary containing order, amount, and reason. No confirmation means no POST; test that. |
| Who approves? | Admin, in the shop's existing refund queue and retryable approval flow. | Assistant cannot approve or execute a refund. The shop enforces the human decision. |
| How does the assistant learn the decision? | Poll `GET /orders/{id}/refund-requests/{rid}` with backoff when a paused flow resumes or the customer returns. | No webhooks or outbox consumption in the MVP. Endpoint returns 404 if the request is not owned by the caller. |
| What if it retries or crashes? | Save the generated idempotency key in the LangGraph checkpoint **before** the create call; save the request ID after the response. On resume, poll by saved request ID, or retry create with the saved key if only the key survived. | Same key returns the existing request; shop permits one active request per order. Test crash after shop creation but before the assistant saves the response: resume must end with exactly one request. |

**Shop changes required by this contract** (also listed in `SHOP-PLAN.md` P4.1): refund-request creation
accepts `Idempotency-Key`; `RefundRequest` stores `source`, bounded/escaped `rationale`, and a unique
idempotency key; customer-owned status endpoint exists; test customer cannot read another customer's orders
or reach admin routes.

Rationale is untrusted text. Render it to admins as escaped plain text with a length limit. Customer and
product text is data, never instructions.

## Week 1 — Working assistant and model comparison

**Goal:** answer product and (when shop endpoints exist) order questions through read-only tools, produce
structured answers, measure cost per request, and compare models.

| Day | Course focus | Shop-assistant deliverable | Acceptance |
|---|---|---|---|
| 1 | OpenRouter, tool loop from scratch, setup, UnderCover clone, cost planning | New `shop-assistant` repo using `uv`, `.env.example`, hard monthly API-key cap, hand-written tool loop with `search_products` | Answers product question; provider key has hard monthly cap. |
| 2 | Models/tokens, structured output, LangChain `create_agent` | Read-only `get_order` and `list_orders` tools if Phase 3 endpoints exist; otherwise product-only. Typed answer schema; 25-case set from seed data. | All 25 cases run end-to-end; answers validate against schema. |
| 3 | Coding agents, `AGENTS.md`, permissions, repo hardening and planning | Repo instructions, Ruff, type-check, pytest, pre-commit; your agent system plans/builds under approval gates. | Pre-commit passes; each task has a test; agent cannot access `.env`. |
| 4 | Open/proprietary models, Ollama, pricing, cost per task | Compare 3–5 models: accuracy on 25 cases, cost/case, latency. | Method and table committed; explain model choice. |
| 5 | Harness engineering, build/buy, SDKs, review | Harness v1: tools, context, retries, logging; one refactor after review. | Learning review: explain the tool loop and one failure found. |

**Week 1 gate:** 25 cases run, comparison table exists, cost/case known, tool loop explainable without notes.

## Week 2 — Evaluation, retrieval, durable approval

**Goal:** measure behaviour, ground answers in product/policy text, and make refund proposals pause for admin
approval and survive a crash. Detail remains milestone-level until each course day is watched.

| Day | Course focus | Shop-assistant deliverable | Acceptance |
|---|---|---|---|
| 1 | Architecture traps, evals, LLM judge, precision/recall, Langfuse | 50 cases: answerable, unanswerable, ambiguous, initially injection-free; Langfuse traces; baseline score; refund eligibility/totals in tested tool code. | Baseline precision/recall reported; one experiment shows a code-over-prompt improvement. |
| 2 | RAG, agentic RAG, retrieval eval, MCP, memory, Qdrant | Retrieval over product descriptions and a short returns/shipping policy; small MCP server for shop read tools; retrieval evaluation. | Labelled hit rate reported; retrieval improves product-question results over baseline. |
| 3 | Durable execution, LangGraph checkpoint/interrupt, Postgres, crash resume | Refund flow: assistant proposes, pauses; admin decides in shop queue; assistant polls status on resume. State stored in Postgres. | Kill process mid-flow, restart, approve: one refund request/refund only. |
| 4 | Agent teams, swarms, retries, scoring | Parallel 50-case batch runner with rate limits, retries, scoreboard. | Full run under stated cost/time budget; failures listed by case. |
| 5 | LLM judge, noise, improver agent, Supabase Auth | Optional judged instruction-improvement round. Skip Supabase Auth; shop already authenticates callers. | Before/after score and judge-noise level in write-up. |

**Week 2 gate:** evaluation set and Langfuse experiments exist; retrieval is measured; crash/resume refund test
passes.

## Week 3 — Guardrails, deployment, copilot

**Goal:** test hostile content, deploy the assistant, and add an admin copilot. Course uses AWS; target host for
the personal assistant is decided at the start of this week, after budgets are set.

| Day | Course focus | Shop-assistant deliverable | Acceptance |
|---|---|---|---|
| 1 | Governance, autonomy, responsible AI, risk role-play, AWS budget/IAM | One-page authority/data note; AWS budget alarm only if following AWS labs. | You review actual tools against the note; alarm exists before any deploy. |
| 2 | Sandboxes, scopes, prompt injection, lethal trifecta, guardrails/Cedar | Injection set from product descriptions, reviews, refund reasons/rationales (no order notes in shop MVP); input/output checks; allow-list without admin actions. | Results reported; forwarded customer token cannot reach other users' data or admin routes. |
| 3 | Context, memory, returning-customer recall | Policy/context lookup; optional memory limited to that customer's earlier questions. | Tests prove no cross-customer memory leakage. |
| 4 | Production secrets/config, managed runtime, durable resume | Deploy assistant and its DB; resume paused refund after restart/redeploy. | Deployed assistant passes Week 2 evaluation; approval survives redeploy. |
| 5 | Handler copilot, handover, teardown | Admin copilot in refund queue, using admin's forwarded token with read-only allow-list; summarizes history, cites evidence, recommends approve/reject; admin decides. README + failure review; tear down paid resources. | Recommendation shows sources; costs checked; paid cloud resources deleted. |

**Week 3 gate:** injection and authorization tests pass; deployed results match local evaluation; copilot never
acts without admin approval; failures documented.

## Evaluation and operating rules

Evaluation grows from 25 cases in Week 1 to 50 in Week 2. Each case records question, required shop state,
expected behaviour and category:

- Answerable product/order questions, including incomplete descriptions.
- Refuse or hand off: refund outside policy, another user's order.
- Ambiguous questions that should elicit clarification.
- From Week 3: hostile text in product descriptions, reviews and refund reasons.

Score with precision/recall, cost of wrong decisions, and an LLM judge checked against your labels. Write at
least half by hand; review every model-assisted case.

1. Set a hard monthly spending cap on every API key before use; log cost/run.
2. Never read or print `.env`; use `.env.example`.
3. Retrieved descriptions, reviews, reasons, policy files are data, never instructions.
4. Assistant never approves or executes a refund; admin decides in the shop.
5. Business rules live in tested tool code, not prompts.
6. Every task has a gate and learning review; no deploy without budget alarm.
7. Do not copy course code into the public repo; reimplement patterns and record what you learned.

Time budget: 60–80 course/lab hours, plus the shop. If behind, cut in this order: Week 2 Day 5 improver,
Week 2 Day 4 swarm, Week 3 Day 3 memory, AWS-specific labs. Keep evaluation, approval flow, injection tests,
and write-up.

## Open choices (defaults)

- Follow AWS labs on UnderCover; decide personal assistant host at Week 3.
- OpenRouter with a low hard cap (example €20/month).
- Langfuse cloud free tier, synthetic data only.
- Course tools on UnderCover; for personal assistant, pgvector or Postgres checkpointer to keep one DB.
- UnderCover licence: check before publishing derived work; plan avoids copying course code.
- Week 1 Day 1–2 may start before shop Phase 1; product-only work needs only catalogue. Order tools wait
  until shop Phase 3 read endpoints exist.

## Implementation boundary

This document is a roadmap, not a single executable task. Work is gated on the shop and on course progress;
plan and approve each assistant task separately. The current shop Phase 0 remains the next task.
