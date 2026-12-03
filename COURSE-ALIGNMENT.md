# Course alignment — UnderCover and this shop

**Purpose.** The course ([AI FDE](https://github.com/ed-donner/undercover)) builds one product: UnderCover, a
travel insurer with a claims queue and an agent that decides claims. This repository builds a different one: a
coffee shop with orders, refunds and reviews. This document records how the two relate — which course
increments carry to the shop, which do not, and what each becomes here.

It exists so that the course sequence drives the assistant work, and so that no one quietly invents a plan that
drifts from what the course teaches.

> **Status (2026-12-03): paused, course first.** The shop is complete and CI is green. The assistant has not
> been started. The decision is to work through UnderCover on the course first, and return to this plan with
> that experience. Nothing here is blocking; the shop will not drift while it waits.

**Companion documents:** [`AI-SUPPORT-PLAN.md`](AI-SUPPORT-PLAN.md) is our plan; this file is the translation
layer against the course. [`SHOP-PLAN.md`](SHOP-PLAN.md) is the shop the assistant will serve.

## The two products

| | UnderCover (course) | This repository |
|---|---|---|
| Domain | Travel insurance claims | E-commerce: catalogue, cart, orders, refunds, reviews |
| Who the agent serves | Claims handlers, deciding claims | Shoppers asking questions; admins working orders |
| Who acts | The agent decides and (over a limit) waits for sign-off | The agent reads, explains and prepares actions; a person approves |
| Money | Payouts, approval limit, straight-through rate | Refunds, full-only, admin approval saga |
| The measurable thing | Decision accuracy, straight-through share, cost per claim | Answer accuracy, tool-call correctness, cost per conversation |
| Gate | `npm run check` | `backend/scripts/test-isolated.sh` + `scripts/e2e-disposable.sh` + CI |

The asymmetry that matters: **UnderCover's agent makes the decision; ours must not.** A shop assistant that
refunds money on its own is a liability, not a feature. Every mapping below respects that, and where the course
hands the agent more authority, this document says so explicitly rather than copying it.

## What carries, brief by brief

The course ships eight product briefs. Each is written as a message from someone at the company, with "what we
want", "what stays the same" and "what done looks like" — the same shape as our `PBIs-shop.md`. That shape is
itself the first thing worth carrying: a brief in the customer's voice, and acceptance criteria that a test can
check.

| Course brief | The course asks for | Carries to the shop? | What it becomes here |
|---|---|---|---|
| **HARNESS** | One run works the whole queue; a watched to-do list; a fresh subagent per claim; look up the manual rather than pasting it; recover from failures; readable instructions | **Yes, mostly** | An assistant that works a queue of support questions rather than claims: a to-do list per session, a subagent per question, retrieval over shop policy (shipping, returns, refund rules) instead of a claims manual, automatic retry on provider errors |
| **DURABLE** | Payout rules as tools; Langfuse tracing; Supabase; sign-off resumes the claim; work survives a restart; nothing happens twice | **Yes** | The refund saga is already this shape: `requested → approving → approved`, provider call outside the transaction, idempotent per request. The agent gains a *durable approval*: it pauses, a person approves, the run resumes. This is the strongest carry in the whole course |
| **SWARM** | A dispatcher over waiting claims; retries; N workers (1–25); tokens, cost and time per claim; evaluation scoreboard; per-claim Langfuse sessions | **Partly** | Parallel triage of open orders or open questions is real work here, but at this shop's volume a swarm is a demonstration rather than an operational need. Worth building to learn the pattern; not worth claiming as necessary |
| **IMPROVE** | Agent config in versions; a judge that grades explanations; an improver whose changes a person approves; a spend limit per round; handler sign-in | **Yes** | Versioned prompt/model configuration, an eval judge over our 25–50 cases, and an improver that proposes a config change which an admin approves. The "cannot change" list matters more here: the improver must not touch prices, refund rules or the eval set |
| **SECURE** | API key for the agent; a check for instructions hidden in a claim; the agent's own API; Lambda-ready | **Yes, and it matters more** | Hostile text lives in product reviews and refund reasons here. The check for injected instructions, the agent's own scoped key, and the refusal to forward a caller's token into a prompt are all required — our plan already commits to "token never in prompt, logs or traces" |
| **CONTEXT** | Tools via a Gateway; the context layer as its own MCP server; a complete decision record; memory of each customer | **Yes** | An MCP server over the shop's read models (orders, refunds, catalogue) plus conversation memory. The "decision record" is our audit log: every assistant-proposed action should leave one |
| **RUNTIME** | Durable runtime; sign off or send back from the dashboard; the agent as an AgentCore app; one run at a time | **Partly** | Deploying is in scope for the course's Week 3 and gives real practice. The infrastructure choice (AgentCore vs Render vs a container) is a cost decision, not a learning one — decide it at the gate, not now |
| **COPILOT** | Straight-through ≥70%, accuracy held, every payout over the limit approved by a person; a chat for handlers in the sidebar | **Yes, inverted** | Our copilot sits in the **admin** dashboard and drafts actions for approval; the straight-through metric becomes "share of questions answered without escalation", and the hard rule stays: money moves only after a person approves |

## What does not carry

- **The domain.** No claims, policies, payouts or handlers. Concepts translate; content does not.
- **Agent authority over money.** The course's agent approves payouts. Ours prepares refunds; a person approves.
  Where a brief assumes the agent decides, we substitute a proposal-and-approve step and record it.
- **Their tech stack as a default.** The course uses Claude Agent SDK, Deep Agents, LangGraph + Postgres,
  Supabase, AWS AgentCore. Each is a decision here, taken at the gate that needs it, with a written reason. The
  shop already has a working stack; adding a durable runtime is not free.
- **Their code.** The course repository has **no LICENSE file**, so the default is all rights reserved. We read it
  for method and patterns and write our own implementation. Nothing from it is copied into this repository, and
  the shop repo stays publishable.

## Where the agent earns its place

An assistant earns its place when a task is repetitive, needs several records read together, has a verifiable
right answer, and sits **before** a person's decision rather than replacing it.

### Shopper-facing (read-heavy, low risk, measurable)

| Process | Why it is real work | Risk |
|---|---|---|
| "Where is my order?" | Order lookup with an ownership check, then the outbox timeline explained in words | low, read-only |
| "Why will checkout not work?" | `CheckoutBlockers` already computes the reasons: stock, missing address, coupon, cart limits. The agent explains them and names the fix | low, read-only |
| "Can I get a refund, and how?" | Needs order status, delivery state, refund history, the two-attempt cap and the withdrawal window together. Filing the request is safe; approving it is not | low to draft |
| Product questions | Descriptions, reviews, compatibility, care instructions | low |

### Admin-facing (the agent prepares, a person commits)

| Process | Why it is real work | Risk |
|---|---|---|
| Refund triage | Read order, payment, history, prior attempts and the stated reason, then draft approve or reject with a reason | medium: money, so approval-gated |
| Ops digest | "What needs attention today": aging pending orders, refunds waiting, expired payments, low stock, failed webhooks. Reads five tables | low |
| Review moderation | Flag hostile text and injection attempts in review bodies. Our data already contains them | low to flag; a person hides |

### Where it must not go

Automatic refunds, cancelling paid orders, price or discount changes, deleting reviews, or holding a write-scope
token. The agent drafts; a person commits.

### What cannot be measured here

The shop has no customers, so deflection rate, time to resolution and cost per ticket are **unmeasurable** —
there is no traffic to deflect. What is measurable and must be reported instead:

- **answer correctness** against the 25–50 case eval set with known right answers
- **tool-call correctness**: did it read the order it claimed to read
- **escalation rate**: how often it correctly says a person must decide
- **cost per conversation**

Say this plainly in any write-up: this is a practice substrate with measurable behaviour, not a business case.

## Surfaces: where a person meets it

| Surface | Right for | Why not a chat |
|---|---|---|
| Order page: "Help with this order" | "where is it", "can I refund this", "why is it stuck" | The order id is already known; a floating chat makes the customer repeat it |
| Checkout: inline explanation | "why will this not go through" | The blockers are already computed. The agent writes the sentence, not a conversation |
| Storefront help entry | product questions, shipping and returns policy | This genuinely is chat: open-ended, no context |
| Admin copilot chat | "what happened with order X", "what needs attention" | The course's COPILOT brief |
| Admin refund queue: drafted decision | approve or reject with a reason | Chat would be worse: the decision point is already a dialog, so the agent pre-fills it and a person clicks |
| Admin dashboard: ops digest | aging orders, waiting refunds, failed webhooks, low stock | Nobody asked a question. A rendered panel, not a conversation |

The pattern: **chat where the question is open-ended, inline where the UI already holds the decision, background
where nobody asked.** Two of the three chosen use cases are not chat-shaped, which is worth knowing before
building a chat UI and forcing everything into it.

## How it touches the store

**Reads** go through the existing REST API with the caller's own token: no service account, no shared
superuser, and the token never enters a prompt, log or trace. The tool call carries it.

**Writes** are proposals, never commits:

1. the agent reads the order, its history and the policy
2. it emits a structured proposal: action, parameters, reason, evidence
3. the proposal is stored with an audit row
4. an admin sees it pre-filled in the dialog that already exists
5. the admin clicks, and the real endpoint runs **with the admin's token**

So the agent needs **no write scope in v1**. It cannot refund, cancel or reprice even if it tries.

Later, the course's CONTEXT brief turns the same read surface into an MCP server, so the tool definitions live
outside the app and the shop stays a plain API.

Every tool call is logged, which is what makes "did it read the order it claimed to read" checkable.

## How this changes our plan

`AI-SUPPORT-PLAN.md` already sequences three weeks with gates. What the course adds is a finer spine — eight
testable increments instead of three phases. The revision:

1. **Adopt the brief format.** Each assistant PBI is written as a customer message with "what we want", "what
   stays the same" and "what done looks like", the way both the course and `PBIs-shop.md` already work.
2. **Build the eval set before the harness.** We need the 25 cases from Week 1 before we can tell whether the
   harness helps. The course does evaluations in Week 2; we should not wait.
3. **Sequence: HARNESS → SECURE → DURABLE → IMPROVE → CONTEXT → RUNTIME → (SWARM, optional).**
   Security moves early because hostile text is already in our data, and durable approval moves before the
   improver because the improver needs a stable base to improve.
4. **Keep the shop's gate.** No assistant change lands without the shop's own suites still green, since the
   assistant's tools read the same API.

## Open questions to settle at the first gate

- Does the assistant live in this repository or its own? The plan says its own repo; the course keeps both in
  one. Our answer: separate repository, one shared API contract, so the shop stays publishable and the
  assistant can be evaluated in isolation.
- Which provider for the model? The course's default is `deepseek/deepseek-v4.1-flash` via OpenRouter. Our
  evaluation set decides, not the course's trials — but the course result is the prior.
- Is a durable runtime needed for a shop assistant, or is a synchronous request with a persisted approval
  enough? Decide at the DURABLE gate with the resume test in hand.
