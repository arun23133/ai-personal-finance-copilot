# AI Personal Finance Copilot

A personal-finance copilot in **pure Python (stdlib only, zero dependencies)**:
accounts and net worth, transaction import (JSON/CSV) with **deterministic,
explainable categorisation**, monthly budgets with alerts, recurring-payment
detection, savings goals, spending analytics, rule-based insights that name their
evidence, and what-if savings projections — plus a REST API, web demo UI and CLI.

> Demo data is fictional and labelled as such. **Educational tool only — not
> financial advice.** It never connects to a real bank; you import transactions
> yourself. Projections assume a constant return, which real markets do not deliver.

## The problem

Most people cannot answer three questions about their own money: *where did it go,
what repeats every month, and am I on track?* Bank statements are raw rows;
budgeting apps are often black boxes ("AI categorised this — trust us"). This
copilot takes the opposite approach:

1. **Explainable categorisation** — keyword rules (yours first, then built-ins);
   every transaction records *which rule matched and why*. Unknown spending stays
   `uncategorised` rather than being guessed, and one custom rule teaches it forever.
2. **Deterministic insights** — budget alerts, savings rate, spending jumps,
   emergency-fund cover, goal risk: each insight names the rule and the exact
   numbers behind it, so it can be checked, not just believed.
3. **Honest projections** — what-if maths shows contributions vs growth and the
   assumed return, with the disclaimer attached to every result.

## Features

| Area | What is implemented |
|---|---|
| Accounts | Checking/savings/cash/investment (assets) and credit-card/loan (liabilities, negative = owed); derived balances; net worth = assets + liabilities |
| Transactions | Manual add; JSON import; CSV import (`date,description,amount[,account_id,category]`); duplicate detection (account+date+amount+normalised description); per-row error reporting instead of aborting |
| Categorisation | 13 built-in categories (income, housing, groceries, dining, transport, utilities, subscriptions, health, shopping, education, transfer, fees, investment) + custom rules that win over built-ins; reason stored per transaction; `recategorise` after adding rules |
| Budgets | Monthly limit per category; spent/remaining/% used; `warning` at ≥80%, `over` at ≥100%, alerts list |
| Recurring detection | Groups by normalised description; ≥3 occurrences, amounts within ±5% of median, cadence weekly/monthly/quarterly/yearly; typical amount, monthly equivalent, next expected date |
| Savings goals | Target, saved, deadline, progress %, required monthly saving to hit the deadline, contributions |
| Analytics | Income / expenses / invested (SIP-style outflows tracked separately from spending), savings rate, spending by category with share, month-by-month series, top merchants, largest expense, uncategorised count, net worth |
| Insights | Budget over/warning, negative or low savings rate, month-on-month spending jump ≥30%, recurring payments + due-soon, emergency-fund months of cover, uncategorised nudge, goal at risk, negative net worth — each with rule name + evidence |
| What-if | Monthly saving × years with monthly compounding, optional annual step-up and starting balance; year-by-year table; months-to-goal; disclaimer on every result |
| API | REST JSON API on stdlib `http.server` (threaded), typed errors (422/404/409), body-size cap, security headers |
| Web demo UI | Net-worth cards, insights, budget bars, goals, recent transactions with categorisation reasons, what-if form (vanilla JS, XSS-escaped) |
| CLI | `demo`, `serve`, `analytics`, `insights`, `accounts`, `net-worth`, `budgets`, `goals`, `recurring`, `transactions`, `create-account`, `add-transaction`, `set-budget`, `create-goal`, `add-rule`, `what-if`, `import-csv` |
| Persistence | Thread-safe JSON store with atomic replace; in-memory mode for tests |

## How categorisation works

```
custom rules (yours)  →  built-in keyword rules  →  positive amount? income
                                                →  otherwise: uncategorised
```

Keyword matching is boundary-aware (`rent` does not match inside `parental`).
Example: `"Netflix subscription"` → `subscriptions` with reason
`built-in rule: 'netflix' -> subscriptions`. Add
`{"keyword": "chai point", "category": "dining"}` and re-categorise to teach it
your local merchants.

## Architecture

```
finance_copilot/
  categorise.py  keyword rules + normalisation (pure functions)
  projection.py  what-if savings / months-to-goal maths (pure functions)
  service.py     FinanceService — accounts, import, budgets, goals,
                 recurring, analytics, insights
  validation.py  strict input checks (rejects bool/NaN/infinity, dates)
  store.py       thread-safe atomic JSON persistence
  server.py      REST API + static web UI (stdlib http.server)
  cli.py         argparse CLI
  demo_data.py   labelled fictional seed: 3 months, budgets, goals
  web/index.html vanilla-JS demo dashboard (no build step)
tests/           43 unittest tests (categorisation, projection, service, API)
examples/        runnable demo + sample CSV
```

Errors are typed (`ValidationError` 422, `NotFoundError` 404, `ConflictError` 409).

## Quickstart

Requires Python 3.10+. No dependencies to install.

```bash
git clone https://github.com/arun23133/ai-personal-finance-copilot.git && cd ai-personal-finance-copilot

# 1) Seed labelled demo data (fictional user, 3 months of transactions)
#    and print insights + analytics
python -m finance_copilot --data /tmp/finance-demo.json demo

# 2) Run the API + web demo UI
python -m finance_copilot --data /tmp/finance-demo.json serve --seed-demo --port 8782
# open http://127.0.0.1:8782

# 3) What-if: save 15,000/month for 15 years at an assumed 10% p.a.
python -m finance_copilot --data /tmp/finance-demo.json what-if '{"monthly_saving":15000,"years":15,"annual_return":0.10,"goal_target":5000000}'

# 4) Run the tests
python -m unittest discover -s tests -v
```

Real output from step 1 (amounts vary slightly by run day):

```
Demo finances (fictional user):
  income=286,920 expenses=149,710 savings_rate=47.82% net_worth=287,410 transactions=55

Insights:
  [positive] Savings rate is 47.03% this month.
  [info] 5 recurring payment(s) detected, about 44,679/month in total.
  [info] Rent payment to landlord (~28,000) expected around 2027-01-02.
  [info] Broadband wifi bill (~999) expected around 2027-01-07.
  [info] Savings/cash cover about 3.3 month(s) of average spending (49,903/month). Educational rule of thumb is often 3-6 months.
  [info] 1 transaction(s) this month are uncategorised; add a custom rule to teach the copilot.
```

## API reference

| Method | Path | Description |
|---|---|---|
| GET | `/health`, `/api/analytics?month=YYYY-MM` | Spending analytics |
| GET | `/api/insights` | Rule-based insights with evidence |
| GET/POST | `/api/accounts` | Accounts with derived balances |
| GET | `/api/net-worth` | Assets, liabilities, net worth |
| GET/POST | `/api/transactions?category=&month=&limit=` | List / add transactions |
| POST | `/api/transactions/import` | JSON array (or `{"transactions": [...]}`) |
| POST | `/api/transactions/import-csv` | `{"csv": "...", "account_id": "ACC-0001"}` |
| GET/POST | `/api/rules`, POST `/api/recategorise` | Custom categorisation rules |
| GET/POST | `/api/budgets?month=YYYY-MM` | Budget status + alerts / set budget |
| DELETE | `/api/budgets/{category}` | Remove a budget |
| GET/POST | `/api/goals`, POST `/api/goals/{id}/contribute` | Savings goals |
| GET | `/api/recurring` | Detected recurring payments |
| POST | `/api/what-if` | Savings projection (+ optional `goal_target`) |

```bash
curl -s -X POST localhost:8782/api/what-if -H 'Content-Type: application/json' \
  -d '{"monthly_saving":15000,"years":15,"annual_return":0.10}'
```

## Configuration

| Env var | Default | Purpose |
|---|---|---|
| `FINANCE_HOST` / `FINANCE_PORT` | `127.0.0.1` / `8782` | API bind address |
| `FINANCE_DATA` | `data/finance.json` | JSON persistence file |

Docker (local demo only — see Limitations): `docker build -t finance-copilot . && docker run -p 127.0.0.1:8782:8782 finance-copilot`

## Limitations (honest)

- **Not financial advice.** Insights use educational rules of thumb (e.g. 3–6 months
  emergency cover, 10–20% savings rate); projections assume a constant return and
  regular saving. Real returns vary and can be negative. Talk to a licensed adviser
  for decisions about your money.
- **No authentication, TLS or rate limiting**, and this API holds financial data:
  bind to localhost (the default) and never publish it on an untrusted network.
  The Docker image binds `0.0.0.0` inside the container, so publish it as
  `-p 127.0.0.1:8782:8782` as above.
- No bank connection: transactions arrive by manual entry or JSON/CSV import only.
  Categorisation is keyword rules, not ML — it will miss merchants until you add a
  custom rule (by design, it says `uncategorised` instead of guessing).
- Single currency per account; analytics totals assume one currency across accounts.
  Transfers between your own accounts should be categorised `transfer` so they are
  excluded from income/expenses.
- JSON-file persistence suits demo/single-instance use, not multi-user production.

## Roadmap

- [ ] Bank-statement parsers for common Indian bank/UPI CSV formats
- [ ] Shared/household budgets and split expenses
- [ ] Bill calendar with due-date reminders from recurring detection
- [ ] Tax-summary export (interest, capital gains categories) for CA review
- [ ] Optional local LLM explanations over the same deterministic evidence
- [ ] Encrypted-at-rest store + authentication for self-hosting

## Author

Built by **Arun Patil** — Web3/blockchain & fintech. MIT licensed; see `LICENSE` and `CONTRIBUTING.md`.
