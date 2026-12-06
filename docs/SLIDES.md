# Presentation (13 slides; the PDF requires none)

Design system for every slide: paper `#F4F1EA` background, ink `#16211D` text, green `#0F6B4F` for approved, red `#B23A2B` for refused; serif titles, sans body; one idea per slide, left aligned.

### 1. Warrant
- **Content:** "Warrant. No warrant, no trade." Problem 5: Autonomous Portfolio Management. Juhi [full name], VIT Chennai, [roll].
- **Talking points:** safety first. **Visual / layout:** large square seal right, title left.
- **Notes:** "I built a portfolio manager where an agent cannot trade a client into a breach."

### 2. The problem
- **Content:** 50 accounts. 2 years. Zero breaches or unsuitable trades.
- **Talking points:** agents err, markets drift, mandates change. **Visual / layout:** three large numbers across.
- **Notes:** "The hard requirement is the zero, on data I have not seen."

### 3. Where common designs fall short
- **Content:** Penalty-based optimisers can trade a limit for return. Checks inside each agent can diverge. Self-reported compliance is not independent evidence.
- **Talking points:** these are design risks, not claims about any product. **Visual / layout:** three columns.
- **Notes:** "I wanted the guarantee to live in one place and be verified from another."

### 4. Our solution
- **Content:** Propose freely. Authorise strictly. Verify independently.
- **Talking points:** three roles. **Visual / layout:** agents, kernel, auditor in a row.
- **Notes:** "Only the kernel can authorise, and only the ledger can move money."

### 5. What is different
- **Content:** Signed single-use warrants. A second implementation that audits. Proof by removing the gate.
- **Talking points:** evidence over assertion. **Visual / layout:** large "11,901 unwarranted trades, including 967 rule violations (liquidity 693, leverage 135, minimum cash 71, round trip 35, halted 33)".
- **Notes:** "Same agents, same data. The only change is the gate."

### 6. Key features
- **Content:** 18 rules; resize or refuse with reasons; breach curing; halts, downgrades and mandate changes; red team; live gate.
- **Talking points:** cover trade, suitability and portfolio scopes. **Visual / layout:** rules table from README.
- **Notes:** "A refusal always says which rule and why."

### 7. Signature: the warrant
- **Content:** Order, check, sign, atomic re-check, execute. Replayed, altered or stale warrants fail.
- **Talking points:** the liquidity race found and fixed. **Visual / layout:** sequence diagram; screenshot `03-gate-resize.png`.
- **Notes:** "My first version could double-allocate firm liquidity. A test proved it; here is the fix."

### 8. User journey
- **Content:** Run, read certificate, open client, test order, see why.
- **Talking points:** compliance officer's view. **Visual / layout:** five-step strip.
- **Notes:** "Meera never needs to read a log file to find out why an order was cut."

### 9. Architecture
- **Content:** the README execution-flow diagram.
- **Talking points:** auditor imports nothing from the engine. **Visual / layout:** diagram full width; kernel highlighted.
- **Notes:** walk one order from signal to certificate.

### 10. Technology
- **Content:** Python standard library; SQLite; SHA-256 and HMAC; integer money; plain HTML and SVG; pytest; Docker.
- **Talking points:** reproducibility. **Visual / layout:** two-column table, choice and reason.
- **Notes:** "No runtime dependencies means nothing to break in your build."

### 11. Demonstration
- **Content:** screenshots `01`, `02`, `03`.
- **Talking points:** refuse a structured note for a conservative client; resize a huge government bond order. **Visual / layout:** certificate large, two verdicts beside it.
- **Notes:** demo live with `make serve`, account C001; screenshots are the fallback.

### 12. Results and honest limits
- **Content:** Measured: 264,137 trades on 20 unseen markets, 0 invariant failures; p99 about 415 µs on sample. Not claimed: alpha (Sharpe 0.223 ± 0.269 across markets). All data synthetic.
- **Talking points:** expected benefit (less compliance rework) is a projection, not measured. **Visual / layout:** measured left, not claimed right.
- **Notes:** "I would rather tell you what it does not show."

### 13. Scale, roadmap and close
- **Content:** Today at 500 accounts: 0 breaches, 29 s run, 29 s audit; liquidity binds. Next: block allocation, incremental audit, signing service, real data. "No warrant, no trade."
- **Talking points:** feasibility and path. **Visual / layout:** three-stage roadmap, tagline large below.
- **Notes:** "Please give me an order you think will get through."
