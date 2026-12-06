# Requirement analysis, concepts and design

## Requirement checklist (from the guidelines PDF)

| Requirement | Mandatory | Status |
|---|---|---|
| Pick one of five problems | Yes | Problem 5 |
| Multi-agent, continuous management, 50 accounts, 2 years | Yes | Done |
| Zero compliance breaches or unsuitable trades | Yes | Done for trade-caused breaches; drift reported separately |
| Public or reviewer-accessible GitHub repo | Yes | **You** |
| Name, roll number, problem, URL, frozen SHA to coordinator by Sunday 5:00 PM IST | Yes | **You** |
| Repo schema: README, SUBMISSION.md, Dockerfile or lockfile, src/, tests/ | Yes | Done |
| One command, end to end, under 3 minutes | Yes | `make run`, about 10 s |
| Strict dependency pinning | Yes | No runtime dependencies; test packages and base image tag pinned |
| Tests proving invariants | Yes | 57 tests |
| No hardcoding or overfitting; out-of-sample, stress | Yes | `--seed`, `--data`, `--stress` |
| No commits after cutoff | Yes | **You** |
| SUBMISSION.md, 8 sections, at most 800 words | Yes | Done; header fields are yours |
| AI assistance log with at least one flaw | Yes | Done (two) |
| Live technical defense | Yes | See DEFENSE.md |
| UI | "Wherever applicable" | Dashboard |
| Slides, demo video, live deployment | Not requested | Optional extras |

**Scoring:** correctness and invariants 35%, engineering 25%, performance and quantitative depth 20%, defense 20%. The bonus tournament applies only to Problem 3.

**Unclear in the PDF (confirm with your coordinator):** the date behind "Sunday"; the exact repo name (the schema shows `yubi-challenge-/`, apparently missing a suffix); the definition of a breach under market drift; the format of any evaluation data. The invariant examples cite Problems 7 and 10, which do not exist in this list.

## Three concepts

| | **Warrant** (chosen) | **Council** | **Client Twin** |
|---|---|---|---|
| Idea | Proof-carrying trades through one gate | Specialist agents debate and vote on trades | Simulate each client's future before trading |
| Users | Portfolio and compliance teams | Investment committees | Relationship managers |
| Innovation | Signed single-use warrants plus an independent auditor | Visible disagreement and dissent records | Personal scenario fan charts |
| Problem fit | Safety is structural | Voting cannot guarantee safety | Strong suitability, weak enforcement |
| Feasibility in about a day | High | Medium; LLM cost and nondeterminism | Medium; hard to validate |
| Demonstrability | Remove the gate and count breaches | Persuasive transcripts | Attractive charts |
| Meets requirements | All | Needs a gate anyway | Needs a gate anyway |

Warrant wins because the largest score (35%) is invariants under unseen inputs, and only it turns that requirement into something provable and testable.

## Signature features

| Feature | How it works | Value | Demo |
|---|---|---|---|
| Warrants | HMAC over order, price, day, account version; re-checked atomically | No unchecked or replayed execution | `tests/test_warrant_integrity.py` |
| Independent audit certificate | Separate rule implementation replays a hash-chained ledger | The system does not mark its own homework | Dashboard seal |
| Gate-off comparison | Same agents, no kernel | Shows what the gate prevents | 11,901 unwarranted trades, including 967 rule violations (liquidity 693, leverage 135, minimum cash 71, round trip 35, halted 33) |
| Resize, not just refuse | Largest admissible lot count | Safe orders still fill | Try the gate: BUY 100000 GOV_1Y |
| Resident red team | Hostile orders throughout the run | Continuous adversarial evidence | 4,343 refused |

The first three are the identity; the rest support them.

## Product identity

- **Name and tagline:** Warrant. *No warrant, no trade.*
- **Mission:** make autonomous money management safe by construction and provable afterwards.
- **Value proposition:** agents may be wrong; the account still cannot be traded into a breach.
- **Philosophy:** propose freely, authorise strictly, verify independently.
- **Audience:** wealth platforms. Personas: *Meera*, compliance officer, needs evidence; *Arjun*, portfolio manager, needs to know why an order was cut.
- **Why it matters:** an unsuitable automated trade harms a real client and repeats at machine speed.
- **Palette:** paper `#F4F1EA`, ink `#16211D`, seal green `#0F6B4F`, refusal red `#B23A2B`, amber `#946000`.
- **Type:** serif headings (Iowan Old Style or Georgia), IBM Plex Sans or system sans, system monospace for hashes. No web fonts are downloaded.
- **Logo concept:** a square seal with a W whose last stroke forms a check mark.
- **Visual direction:** a legal certificate and ledger, not a trading terminal.

## Experience design

- **Architecture and navigation:** one scrolling page: certificate, client book, gate, blocked orders, performance.
- **Journey:** run, read the certificate, open a client, test an order, inspect refusals.
- **Onboarding:** the scope line and the gate's instruction text; sample data is preloaded.
- **Interactions:** account picker, order form, rule filter.
- **States:** checking, warranted, resized, refused, server unavailable, invalid input, no matching blocked orders, failed audit (red seal).
- **Accessibility and responsiveness:** labelled controls, visible focus, verdicts stated in words as well as colour, scrollable tables, tested at 390 px and 1200 px. No formal accessibility audit was done.
