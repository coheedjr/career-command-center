# Security Policy

## 1. Principles

| Principle | Implementation |
|---|---|
| Local-first | No cloud inference; all data stays on user machines |
| Least privilege | Default API target is `127.0.0.1`; network access is restricted |
| Trust no external input | Job descriptions, scraped pages, emails are untrusted text |
| Human approval gate | No application or correspondence is sent without explicit user consent |
| Auditability | All AI interactions and errors are logged |

## 2. Data Classification

| Category | Examples | Handling |
|---|---|---|
| PII (sensitive) | Name, email, phone, address | Encrypted at rest; never logged |
| Career data (sensitive) | Work history, education, skills, salary expectations | Stored locally; never transmitted except to local API |
| External data (untrusted) | Job descriptions, emails, web pages | Sanitised before rendering; never executed |
| Credentials (critical) | API keys, database passwords | Loaded from environment; never committed |

## 3. Input Sanitisation

All user-supplied and external text is treated as untrusted:

- **Rendering:** User input in Markdown reports is sanitised to prevent injection.
- **File parsing:** YAML and Markdown parsers use safe-mode loaders.
- **No code execution:** External data is never piped to a shell or executed.

## 4. API Security

### 4.1 Inference Server

| Setting | Value | Rationale |
|---|---|---|
| Default base URL | `http://127.0.0.1:18111/v1` | Local-only; no internet access |
| Override | Configurable via `config.py` or environment | Flexibility for deployment |
| No API keys in code | Loaded from environment only | Prevents accidental commit |
| Request logging | Full request/response logged | Audit trail for debugging |

### 4.2 Rate Limiting

The LLM is locally hosted; rate limits are set by vLLM configuration, not the application. The client includes a configurable retry delay to avoid overwhelming the server.

## 5. Human Approval Gates

The following actions require explicit user approval before execution:

| Action | Approval Mechanism |
|---|---|
| Generate local draft (resume, cover letter) | Draft written to disk; user reviews before use |
| Submit application | (Phase 2) — Explicit CLI confirmation prompt |
| Send correspondence | (Phase 3) — Explicit CLI confirmation prompt |
| Disclose personal information | Explicit user approval required |
| Delete data | Explicit confirmation flag |

Local draft generation does not require individual human approval.
External submissions, correspondence, and PII disclosure require explicit consent.

## 6. Git Security

### 6.1 Gitignore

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

### 6.2 Pre-commit Checks

A pre-commit hook (Phase 2) will scan for:

- API keys and tokens (regex patterns)
- Email addresses and phone numbers (PII patterns)
- Passwords and secrets in config files

## 7. Error Handling and Logging

| Level | Content | Logged to |
|---|---|---|
| ERROR | Validation failures, API errors, unhandled exceptions | `logs/error.log` |
| WARN | Retry attempts, partial validation, deprecated usage | `logs/warn.log` |
| INFO | Pipeline start/finish, API calls (sanitised) | `logs/info.log` |
| DEBUG | Full request/response payloads (sanitised) | `logs/debug.log` |

PII is never written to log files. Sensitive fields (email, phone, API keys) are redacted before logging.

## 8. Threat Model

| Threat | Mitigation |
|---|---|
| LLM prompt injection via malicious job description | Sanitise input; use structured prompts with clear boundaries |
| Data exfiltration by compromised local API | Network-restricted to `127.0.0.1` |
| Accidental credential commit | `.gitignore` + pre-commit hooks |
| Unauthorized file access | File permissions on profile, database, credentials directories |
| Data loss from accidental overwrite | Preserve originals; write to new files in `reviewed/` |
| Supply chain risk (PyPI packages) | Pin dependency versions; review dependencies before upgrading |

## 9. Compliance Notes

- No personal data is transmitted to third-party services.
- No cloud inference providers are used.
- All data processing is local.
- The user retains full ownership and access to all data at all times.
