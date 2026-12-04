# Career Command Center

An AI-powered career management platform that reduces the manual effort required to discover, evaluate, prepare for, and track job applications.

## Product Vision

A locally hosted system that helps a single user **maximize viable employment opportunities, reduce application preparation effort, and improve employment outcomes**.

Career Command Center is a **productivity and opportunity management platform**, not a precise candidate-ranking engine. It prioritises automated job discovery, evidence-based assessment, and human-in-the-loop decision making.

### Key Principles

| Principle | Implication |
|---|---|
| Local-first | All data stays on the user's machines; no cloud inference or external data stores in the MVP. |
| Deterministic core | Calculations, database operations, validation, and business rules are pure Python. |
| AI for interpretation | LLMs assist with extraction, semantic matching, reasoning, and prose generation only. |
| Discovery first | Automated job discovery is the primary product value. |
| Four-dimensional assessment | Hard constraints, mandatory qualifications, candidacy priority, and workflow status are independent. |
| Broad candidacy bands | Strong, Competitive, Stretch, Low relevance — not precise numerical ranking. |
| Evidence-based claims | Every AI-generated career claim is linked to a source in the candidate profile. |
| Human-in-the-loop | No application submission or correspondence goes out without explicit approval. |
| Fail-closed | No production fallback may bypass required validation or user approval. |

## Quick Start (MVP)

```bash
# Activate the virtual environment
python -m venv .venv && source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run the analysis pipeline
python -m src.main \
  --profile profile/candidate.yaml \
  --jobs jobs/inbox/ \
  --api-url http://127.0.0.1:18111/v1
```

See `docs/ARCHITECTURE.md` for module details and `docs/TESTING.md` for the testing strategy.

## Project Structure

```
career-command-center/
├── src/                      # Application source code
│   ├── main.py               # CLI entry point
│   ├── config.py             # Settings and provider resolution
│   ├── loader.py             # Profile and job file loaders
│   ├── inference/            # LLM abstraction layer
│   ├── evaluation/           # Qualification extraction & scoring
│   ├── discovery/            # Automated job discovery adapters (Phase 2)
│   ├── submit/               # Application submission adapters (Phase 3)
│   ├── applications/         # Application workflow (draft, approval, tracking)
│   └── models/               # Pydantic data schemas
├── profile/                  # Candidate knowledge base (YAML, gitignored)
├── jobs/                     # Job description storage (gitignored)
│   ├── inbox/                # Raw inbound job descriptions
│   └── reviewed/             # Jobs that have been assessed
├── applications/             # Generated assets and tracking data (gitignored)
├── tests/                    # pytest test suite
├── docs/                     # Design and reference documents
├── templates/                # Markdown templates for outputs
├── database/                 # SQLite database files (gitignored)
├── benchmarks/               # Model capability benchmarks
└── workflows/                # Automation recipes (future)
```

## Documents

- [Product Requirements Document](docs/PRD.md) — Product priorities, business rules, functional requirements
- [Architecture](docs/ARCHITECTURE.md) — Module structure, data models, adapter interfaces, assessment model
- [Roadmap](docs/ROADMAP.md) — 6-phase implementation plan
- [Testing Strategy](docs/TESTING.md) — Test pyramid, fixture data, CI quality gates
- [Security](docs/SECURITY.md) — Privacy, data classification, approval gates, threat model

## Dependencies

- Python 3.11+
- Pydantic (data validation)
- httpx (HTTP client)
- PyYAML (profile parsing)
- pytest (testing, dev only)

## License

Proprietary — built for personal use.
