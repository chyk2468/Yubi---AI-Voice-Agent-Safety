# Yubi Engineering Campus Challenge (VIT): Summary

Source: `docs/VIT X Yubi Assignment.pdf` (4 pages)

## The task
Pick **one** of five systems-engineering problems taken from Yubi's production work. Build a solution in any stack (AI coding assistants are allowed), then defend your design live with their platform engineering team. They are not testing algorithm puzzles.

## The 5 problem statements
| # | Problem | What to build |
|---|---------|---------------|
| 1 | High-Precision Bond Pricing Engine | A deterministic, high-throughput pricer that handles market data, term-sheet conventions, day-count fractions, cash-flow schedules and price elasticity of demand |
| 2 | Illiquid Asset Valuation & Uncertainty Calibration | An inference engine that prices fixed-income instruments which rarely trade, giving point estimates plus mathematically sound confidence measures |
| 3 | Adversarial Market-Making Agent | An automated market maker that quotes profitably and holds up against adverse selection and toxic order flow |
| 4 | AI Voice Agent Safety & Invariant Verification | A validation framework that continuously audits voice agents handling 100,000 calls a day for policy violations and safety breaches |
| 5 | Autonomous Portfolio Management System | A multi-agent system that manages 50 client accounts over a simulated 2 years with zero compliance breaches or unsuitable trades |

**Bonus:** Problem 3 entries go into an algorithmic trading tournament with a live leaderboard and a live head-to-head final.

## Submission
- **Hard cutoff: Sunday, 5:00 PM IST.** Commits after that are disqualified.
- Send your campus coordinator:
  1. Full name and college roll number
  2. Problem number and title
  3. Public GitHub repo URL (or access for their reviewers)
  4. The frozen commit SHA (made at or before the cutoff)
- Don't push to the submitted branch after the deadline.

## Required repo layout
```
yubi-challenge-<...>/
├── README.md       # architecture / execution flow + run commands
├── SUBMISSION.md   # write-up (template below, max 800 words)
├── Dockerfile      # or a pinned lockfile (pyproject.toml / Cargo.lock)
├── src/            # modular code
└── tests/          # unit, edge-case and invariant tests
```

## Mandatory technical rules
1. **One command** (e.g. `make run` / `docker run`) builds and runs everything end to end on sample data in **under 3 minutes**.
2. **Pin every dependency.** A build that fails in their container is an instant fail.
3. **Invariant tests:** automated tests that prove the core guarantees of your system.
4. **No hardcoding or overfitting.** They will run it on out-of-sample data, stress loads and live opposing agents.
5. **Code freeze** at the deadline. They check out the exact SHA you submit.

## SUBMISSION.md template (max 800 words)
Header: problem number and title, name, college and roll number, repo link, commit SHA.
1. Problem definition
2. Solution approach and use case: step-by-step from the user's view, plus trade-offs and why
3. UI design (if relevant)
4. System architecture and technical approach: the math/domain model, and why you chose your data structures, algorithms and frameworks
5. Invariants, concurrency and edge conditions: guarantees, edge cases and adversarial scenarios you test
6. Benchmarks: numbers such as latency percentiles, throughput, Sharpe ratio, precision/recall or calibration, with the environment and data assumptions
7. Trade-offs and scalability limits: what breaks at 10x scale and how you'd fix it
8. **AI assistance audit log (mandatory):** which AI tools you used, and at least one case where the AI produced wrong logic or a bug, with how you diagnosed and fixed it

## Scoring
| Pillar | Weight |
|--------|--------|
| Correctness & system invariants | 35% |
| Engineering rigor & maintainability | 25% |
| Performance & quantitative depth | 20% |
| Technical defense (live) | 20% |

## Notes
- The PDF's example invariants mention "Problem 4 (zero double-fills)", "Problem 7" and "Problem 10", and the example title "Low-Latency Smart Order Router". None of these match the five problems listed, so they look like leftovers from an older version. Follow the five listed problems.
- Correctness carries the most weight (35%), so a smaller system with strong invariant tests beats a larger system without them.
