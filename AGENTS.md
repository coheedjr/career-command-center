# Agent Guidelines

These rules govern how AI agents (including OpenCode agents) interact with this codebase.

## Do

- Read before writing: consult existing documents and code before making changes.
- Follow the architecture in `docs/ARCHITECTURE.md` and the schema definitions in `src/models/`.
- Keep changes small, focused, and well-documented.
- Write deterministic logic for calculations, validation, and business rules.
- Use the inference abstraction (`src/inference/`) for all LLM calls; never call an API directly.
- Maintain test coverage for business logic and schema validation.
- Preserve original source documents; never overwrite user data.
- Ask for clarification when requirements are ambiguous.

## Do Not

- Implement features outside the approved scope without written approval.
- Commit personal information, credentials, or environment-specific secrets to Git.
- Fabricate employment history, education, achievements, or qualifications.
- Make numerical totals authoritative via the LLM; always compute totals in Python.
- Allow missing evidence to be classified as NOT_MET automatically.
- Submit applications or send correspondence without human approval.
- Install packages, execute shell commands, or modify `opencode.json` without approval.
- Invent candidate information or sample data for implementation.

## File Creation Order

1. `src/models/` — Pydantic schemas (never change)
2. `src/inference/` — API client wrapper
3. `src/evaluation/` — Extraction and scoring logic
4. `src/reporting/` — Report generators
5. `src/main.py` — CLI entry point (orchestrates the above)
6. `tests/` — Corresponding test cases

## LLM Interaction Rules

When using the LLM for extraction, reasoning, or writing:

1. Always provide the relevant candidate profile data as context.
2. Ask the model to return structured JSON matching the Pydantic schemas in `src/models/`.
3. Validate every response against the schemas before using it.
4. Tag every career claim with its source reference (e.g., `profile.experience[0].title`).
5. If validation fails, retry with a more constrained prompt or flag for human review.

## Data Files

| Directory | Purpose | Git Status |
|---|---|---|
| `profile/` | Candidate knowledge base | Git ignored (user data) |
| `jobs/inbox/` | Raw job descriptions | Git ignored |
| `jobs/reviewed/` | Assessed job descriptions | Git ignored |
| `applications/` | Application tracking | Git ignored |
| `database/` | SQLite database | Git ignored |
| `templates/` | Reusable Markdown templates | Tracked in Git |

## Commit Convention

Use descriptive commit messages:

```
feat(evaluation): add qualification gap analysis
fix(inference): handle empty API response gracefully
docs: update architecture diagram
test(evaluation): coverage for UNKNOWN qualification status
```

## Emergency Overrides

If the LLM returns malformed or untrustworthy output:

1. Check the validation error logs.
2. Retry with a simpler prompt (one task at a time).
3. Fall back to manual review before proceeding.
4. Log the failure and the retry strategy in the issue tracker.
