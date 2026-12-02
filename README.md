# Career Command Center

An AI-powered career management platform that reduces the manual effort required to discover, evaluate, prepare for, and track job applications.

## Product Vision

A locally hosted system that helps a single user make evidence-based career decisions by:

- Ingesting a structured candidate profile once.
- Evaluating any job description against that profile automatically.
- Producing actionable reports: alignment scores, gap analysis, and tailored application assets.

The design prioritises privacy, correctness, and extensibility over novelty.

## Key Principles

| Principle | Implication |
|---|---|
| Local-first | All data stays on the user's machines; no cloud inference or external data stores in the MVP. |
| Deterministic core | Calculations, database operations, validation, and business rules are pure Python. |
| AI for interpretation | LLMs assist with extraction, semantic matching, reasoning, and prose generation only. |
| Traceable claims | Every AI-generated career claim is linked to a source in the candidate profile. |
| Human-in-the-loop | No application submission or correspondence goes out without explicit approval. |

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
│   ├── inference/            # LLM abstraction layer
│   ├── evaluation/           # Qualification extraction & scoring
│   ├── reporting/            # Report generation
│   └── models/               # Pydantic data schemas
├── profile/                  # Candidate knowledge base (YAML)
├── jobs/                     # Job description storage
│   ├── inbox/                # Raw inbound job descriptions
│   └── reviewed/             # Jobs that have been assessed
├── applications/             # Tracking data for submitted applications
├── tests/                    # pytest test suite
├── docs/                     # Design and reference documents
├── templates/                # Markdown templates for outputs
├── database/                 # SQLite database files (gitignored)
├── benchmarks/               # Model capability benchmarks
└── workflows/                # Automation recipes (future)
```

## Documents

- [Product Requirements Document](docs/PRD.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Roadmap](docs/ROADMAP.md)
- [Testing Strategy](docs/TESTING.md)
- [Security](docs/SECURITY.md)

## Dependencies

- Python 3.11+
- Pydantic (data validation)
- httpx (HTTP client)
- PyYAML (profile parsing)
- pytest (testing, dev only)

## License

Proprietary — built for personal use.
