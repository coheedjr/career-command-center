# Security Policy

## 1. Principles

| Principle | Implementation |
|---|---|
| Local-first | No cloud inference; all data stays on user machines |
| Least privilege | Default API target is `127.0.0.1`; network access is restricted |
| Trust no external input | Job descriptions, scraped pages, emails are untrusted text |
| Human approval gate | No application or correspondence is sent without explicit user consent |
| Auditability | All AI interactions and errors are logged |
| Privacy by design | No personal data, credentials, or real career information in tracked documentation |

## 2. Data Classification

| Category | Examples | Handling |
|---|---|---|
| PII (sensitive) | Name, email, phone, address | Stored locally; never committed to Git |
| Career data (sensitive) | Work history, education, skills, salary expectations | Stored locally; never transmitted except to local API |
| External data (untrusted) | Job descriptions, emails, web pages | Sanitised before rendering; never executed |
| Credentials (critical) | API keys, database passwords | Loaded from environment only; never committed |
| Application data (sensitive) | Submitted applications, employer responses, screening answers | Stored locally; never committed to Git |

## 3. Privacy Requirements

All tracked project documentation and source code is user-agnostic.

- **No real personal information** — Name, email, salary, employment history, application history, employer correspondence or private network configuration are not embedded in tracked files.
- **Fictional examples only** — Documentation uses synthetic data and fictional examples.
- **Private configuration stored separately** — Personal career data and configuration is stored in private, Git-ignored local directories.
- **Generic configuration templates** — Configuration templates use placeholder values rather than actual user values.
- **Generated documents excluded** — Application documents, databases, logs, credentials and local environment files are excluded from version control.
- **Local inference preserved** — All inference runs locally on the user's DGX Spark infrastructure.

## 4. Input Sanitisation

All user-supplied and external text is treated as untrusted:

- **Rendering:** User input in Markdown reports is sanitised to prevent injection.
- **File parsing:** YAML and Markdown parsers use safe-mode loaders.
- **No code execution:** External data is never piped to a shell or executed.

## 5. API Security

### 5.1 Inference Server

| Setting | Value | Rationale |
|---|---|---|
| Default base URL | `http://127.0.0.1:18111/v1` | Local-only; no internet access |
| Override | Configurable via `config.py` or environment | Flexibility for deployment |
| No API keys in code | Loaded from environment only | Prevents accidental commit |
| Request logging | Full request/response logged | Audit trail for debugging |

### 5.2 Discovery Source Adapters

Discovery adapters access external job sources through permitted APIs or authorized integrations only. Adapters do not bypass authentication controls or terms of service.

### 5.3 Submission Adapters

Submission adapters operate within employer platform constraints:

- **No platform restriction bypass:** Adapters never circumvent authentication, CAPTCHA, MFA or anti-automation controls.
- **Explicit user authorization:** Each submission requires explicit Gate 2 approval before execution.
- **Legal declarations:** Adapters never auto-accept legal attestations, consent statements or declarations on behalf of the user.
- **Duplicate prevention:** Submission records include deduplication checks to prevent accidental duplicate applications.
- **Evaluation reuse integrity:** Evaluation fingerprints (SHA-256 of material inputs + policy version) prevent duplicate evaluations on re-runs. Policy version bumps invalidate stale decisions, ensuring evaluations always reflect current logic.

### 5.4 Rate Limiting

The LLM is locally hosted; rate limits are set by vLLM configuration, not the application. The client includes a configurable retry delay to avoid overwhelming the server.

## 6. Human Approval Gates

The following actions require explicit user approval before execution:

| Action | Approval Gate | Mechanism |
|---|---|---|
| Generate local draft (resume, cover letter) | None (draft only) | Draft written to disk; user reviews before use |
| Approve opportunities for preparation | Gate 1 | Batch CLI approval prompt |
| Prepare application materials | Gate 1 (pre-auth) | Automatic, triggered by Gate 1 approval |
| Review and approve application for submission | Gate 2 | Individual application review with revision capability |
| Submit application | Gate 2 (post-approval) | Explicit confirmation at submission time |
| Send correspondence | Gate 2 | Explicit CLI confirmation prompt |
| Disclose personal information | Gate 2 | Explicit user approval required |
| Delete data | — | Explicit confirmation flag |

**Gate 2 invalidation:** If material application content changes after Gate 2 approval, the approval is invalidated and the user must re-approve before submission.

Local draft generation does not require individual human approval. External submissions, correspondence, PII disclosure and legal declarations require explicit consent.

## 7. Git Security

### 7.1 Gitignore

The following patterns prevent accidental commits of sensitive data:

```
.env
.env.*
.venv/
__pycache__/
*.db
*.sqlite
*.pem
*.key
profile/
jobs/
applications/
database/
logs/
credentials/
```

### 7.2 Pre-commit Checks

A pre-commit hook (Phase 2) will scan for:

- API keys and tokens (regex patterns)
- Email addresses and phone numbers (PII patterns)
- Passwords and secrets in config files

## 8. Error Handling and Logging

| Level | Content | Logged to |
|---|---|---|
| ERROR | Validation failures, API errors, unhandled exceptions | `logs/error.log` |
| WARN | Retry attempts, partial validation, deprecated usage | `logs/warn.log` |
| INFO | Pipeline start/finish, API calls (sanitised) | `logs/info.log` |
| DEBUG | Full request/response payloads (sanitised) | `logs/debug.log` |

PII is never written to log files. Sensitive fields (email, phone, API keys) are redacted before logging.

## 9. Threat Model

| Threat | Mitigation |
|---|---|
| LLM prompt injection via malicious job description | Sanitise input; use structured prompts with clear boundaries |
| Data exfiltration by compromised local API | Network-restricted to `127.0.0.1` |
| Accidental credential commit | `.gitignore` + pre-commit hooks |
| Unauthorized file access | File permissions on profile, database, credentials directories |
| Data loss from accidental overwrite | Preserve originals; write to new files in `reviewed/` |
| Supply chain risk (PyPI packages) | Pin dependency versions; review dependencies before upgrading |
| Automated submission abuse | Dual approval gates; platform restrictions enforced; duplicate prevention |
| Legal liability from false declarations | No auto-acceptance of legal attestations; explicit user authorization required |
| Duplicate applications across employers | Submission records include deduplication checks |

## 10. Compliance Notes

- No personal data is transmitted to third-party services.
- No cloud inference providers are used.
- All data processing is local.
- The user retains full ownership and access to all data at all times.
- Application submission adapters comply with employer platform terms of service.
- Fully autonomous submission without user approval is outside the approved product scope.
