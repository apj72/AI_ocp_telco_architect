# AI OCP Telco Architect

This is a separate project from the installed TPS Architect. Its default URL is
`http://localhost:8871`. It uses this checkout's `data/`, `output/`, and
`work/workspace/` directories, plus `AI_ARCHITECT_*` settings. It does not use
the TPS service on port 8771 or its home-directory workspace. Generated context
from older versions must be regenerated to update callback URLs and paths.

A web application for building and managing partner-specific OpenShift Telco RDS knowledge bases. TPS aggregates partner data from Jira, SharePoint, and direct entry into structured knowledge bases, then loads that context into a Codex or Claude Code Architect session.

The problem: partner-specific RDS knowledge — support exceptions, operator version pins, architecture decisions, configuration constraints — is scattered across Jira tickets, SharePoint documents, and tribal knowledge. There's no structured way to give an AI assistant the full picture when reviewing partner manifests or assessing deviations.

TPS solves this by providing a per-partner knowledge base with an embedded Architect console. Each partner gets isolated data (tickets, domains, releases, operators, knowledge entries, learned documents, research topics), and the framework generates a portable context directory that loads all of it into the model session.

> **[Read the User Guide](docs/user-guide.html)** — step-by-step walkthrough with architecture diagrams covering setup, features, security, and deployment.

## Key Features

- **Partner Management** — create and manage multiple partners, each with isolated data
- **ECOPS Ticket Import** — pull support exception tickets from Jira, categorise by domain, map to releases
- **Knowledge Base** — curated facts (architecture, configuration, limitations, validated findings, non-negotiables) from documents, research, or direct entry
- **Document Learning** — connect SharePoint sites or web pages, browse folder structures, extract content into the knowledge base
- **Research Topics** — track ongoing research with notes, linked sources, and conversation logs that persist across sessions
- **Context Generation** — produce a portable Architect context directory with all partner knowledge embedded
- **Architect Console** — selectable Codex or Claude Code session on each partner page, running with full partner context
- **Release & Operator Tracking** — map partner releases to OCP versions with GA/EOL dates; pin operator versions per release

## Quick Start

**Prerequisites:** Python 3.10+ and an installed, authenticated Codex CLI or Claude Code CLI. Log in using `codex login` or `claude` before starting TPS.

```bash
git clone <repo-url>
cd tps_framework
pip install -r requirements.txt
./scripts/start.sh
# Open http://localhost:8871
```

```bash
# Custom port
AI_ARCHITECT_PORT=9000 ./scripts/start.sh

# Stop
./scripts/stop.sh
```

## Running Tests

```bash
bash scripts/test.sh -q
# Run just the provider configuration tests:
bash scripts/test.sh tests/test_architect.py -q
```

The runner creates `.venv` and installs `requirements-test.txt`, sharing core
dependency versions with the app. It does not require API keys, Claude CLI,
browser downloads, or the optional document extraction packages. The first run
requires access to PyPI. Once dependencies are installed, run tests directly with
`.venv/bin/python -m pytest -q`.

These tests do not validate live conversations with either provider.

## Setup Guide

1. **Start the app** — run `./scripts/start.sh` and open `http://localhost:8871`
2. **Create a partner** — click the gear icon, enter the partner name
3. **Configure Jira** — on the partner page, open Jira Settings. Choose MCP mode (uses atlassian-rovo MCP server, no token needed) or API Key mode (Jira URL + email + API token). Set the ECOPS project key and version prefix
4. **Import tickets** — click "Import from Jira" to pull support exception tickets. Assign domains and releases as they come in
5. **Add knowledge** — enter facts directly, or connect document sources (SharePoint/web) and use the Review Queue to learn documents
6. **Generate context** — click "Generate Skill" to produce a partner context directory under `output/`
7. **Choose Codex or Claude Code** — select the provider and optional model on the partner page, then click Start Session. Generated partner context loads automatically.
8. **Switch providers** — end the current session, select the other provider, and start a new session. Prior research stays in the partner knowledge base; provider conversation state is separate.

Codex is the application default. To start with Claude Code instead:

```bash
AI_PROVIDER=claude ./scripts/start.sh
```

Optional settings are `CODEX_COMMAND` (default `codex`), `CODEX_MODEL`,
`CLAUDE_COMMAND` (default `claude`), and `CLAUDE_MODEL`. A blank model uses
that CLI's configured default. Each CLI uses the login of the user running TPS.
Availability in the selector checks for the executable; it does not verify login.

Before asking a question, select a research topic with `work on <topic>` or
create one with `create a new topic called <name>`. The console asks you to
choose a topic when it cannot route your prompt. Select the topic and resend
your question. If Claude Code keeps the blocked prompt in the input, replace
it with the topic command first.

Codex uses `codex exec --json` and resumes the specific thread for subsequent
prompts within a browser session. It runs in a read-only sandbox, returns completed
responses, and uses the app's topic routing and audit callbacks. Requests time out
after five minutes; ending the session cancels the running process. Claude Code
uses its interactive terminal and generated lifecycle hooks. CLI tools and MCP
access depend on each provider's local configuration. See the
[official Codex non-interactive documentation](https://learn.chatgpt.com/docs/non-interactive-mode).

The previous Responses API backend remains available as **OpenAI API (legacy)**
with `AI_PROVIDER=openai`, `OPENAI_API_KEY`, and optional `OPENAI_MODEL`.
It is separate from Codex CLI.

## Backup & Restore

TPS automatically backs up the SQLite database and workspace on startup, following a weekday schedule:

| Day | File | Retention |
|-----|------|-----------|
| Monday | `weekly_YYYY-MM-DD.zip` | Last 4 weeks |
| Tue–Fri | `daily.zip` | Overwritten each day |

Backups are stored in `data/backups/` and validated with SQLite `PRAGMA integrity_check` before being accepted.

**Manual backup/restore** is available from Settings in the web UI. Manual backups are timestamped and never auto-deleted. Restoring creates a safety backup of the current state first.

**CLI backup** for cron jobs:

```bash
./scripts/backup.sh                  # Default destination: data/backups/
./scripts/backup.sh /mnt/nas/tps     # Custom destination
```

Both methods bundle the database and full workspace (`work/workspace`) into a single zip, using SQLite's online backup API for a consistent copy without stopping the server.

> **Note:** If restoring on a different machine, the same `AI_ARCHITECT_MASTER_KEY` is required to decrypt stored Jira tokens and auth credentials.

## Security

### Default Posture

TPS binds to `127.0.0.1` (localhost only) by default. No authentication is required for local development. Before exposing on a network, configure password protection and encryption.

### Password Protection

```bash
export AI_ARCHITECT_SECRET=your-password-here
./scripts/start.sh
```

Protected pages redirect to `/login`. The Architect WebSocket requires the login cookie and checks the browser's origin. Embedded Claude Code receives a separate token for its audit callbacks. Regenerate existing partner context so Claude picks up the updated callback settings.

### Encryption at Rest

```bash
# Generate a Fernet key (one-time, save it somewhere safe)
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

export AI_ARCHITECT_MASTER_KEY=<key from above>
```

Jira API tokens and auth source credentials are encrypted with the Fernet key before being stored in SQLite. Existing plaintext rows are encrypted on next save. Without the key, credentials are stored in plaintext.

### Credential Handling

- Jira API tokens are **never sent back to the browser** — the token form shows a placeholder when a token is already configured
- Leave the token field blank when editing to preserve the existing token
- Auth source credentials (SharePoint cookies, bearer tokens) follow the same encrypt-at-rest pattern

### Security Headers

TPS sets the following headers on all responses:
- `Content-Security-Policy` — restricts script/style sources to self, blocks object embeds and framing
- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `Referrer-Policy: same-origin`

### XSS Prevention

All user-supplied content rendered via JavaScript is escaped through a dedicated `esc()` function before innerHTML insertion, covering topic titles, directory names, breadcrumbs, and error messages.

### Database File Permissions

The SQLite database is created with mode `0600` (owner read/write only), preventing other users on a shared system from reading partner data or credentials.

### Dependency Pinning

All Python dependencies in `requirements.txt` are pinned to exact versions to prevent supply-chain attacks via malicious package updates.

### Data Isolation

Each deployment is single-user. No data sharing between partners or users. The SQLite database and generated skill outputs are gitignored — credentials and commercially sensitive information stay local to the machine.

## Deployment

### Local Development

```bash
./scripts/start.sh
```

### Docker / Podman

```bash
docker compose up --build -d
docker compose exec architect codex login --device-auth
docker compose exec architect claude auth login
```

Use `podman compose` in place of `docker compose` when using Podman. Open
`http://localhost:8871` on the host. The image runs Uvicorn in the foreground
as a non-root user and includes both CLIs. Sign in to the provider you intend
to use. The named `/data` volume keeps the SQLite database, backups, generated
context, workspace and CLI sign-ins across container recreation.

Codex's read-only command sandbox needs Bubblewrap. Some rootless container
runtimes deny its `devpts` mount, which prevents sandboxed commands. For that
runtime, run Codex from the local installation or select Claude Code in the
container. [Upstream Codex issue](https://github.com/openai/codex/issues/33065)

Set `AI_ARCHITECT_SECRET` and `AI_ARCHITECT_MASTER_KEY` in the environment or
a local Compose `.env` file. Use a new deployment volume or restore an app
backup when moving from a local checkout. Interactive browser capture of
SharePoint credentials requires a desktop and runs from the local installation.

### Systemd

A service unit is provided at `scripts/ai-ocp-telco-architect.service`. Copy to `/etc/systemd/system/`, adjust paths, and enable:

```bash
sudo systemctl enable --now ai-ocp-telco-architect
```

## Environment Variables

| Variable | Purpose | Default |
|----------|---------|---------|
| `AI_ARCHITECT_SECRET` | Password for web UI access | _(none — no auth)_ |
| `AI_ARCHITECT_MASTER_KEY` | Fernet key for encrypting credentials at rest | _(none — plaintext)_ |
| `AI_ARCHITECT_HOST` | Bind address | `127.0.0.1` |
| `AI_ARCHITECT_PORT` | Listen port | `8871` |
| `AI_ARCHITECT_DATA` | SQLite and backup directory | `data` |
| `AI_ARCHITECT_OUTPUT` | Default directory for generated context | `output` |
| `AI_ARCHITECT_WORKSPACE` | Working directory for topics and research | `work/workspace` |

## Project Structure

```
├── tps/                     # Python package
│   ├── app.py               # FastAPI routes + WebSocket terminal
│   ├── backup.py            # Backup/restore with validation
│   ├── db.py                # SQLite schema + queries
│   ├── skill_gen.py         # Generates OpenAI Architect context directories
│   ├── terminal.py          # WebSocket bridge for the OpenAI Responses API
│   ├── doc_browse.py        # SharePoint/web document browsing
│   ├── auth_capture.py      # Browser-based auth capture
│   ├── research.py          # Source fetching + content extraction
│   ├── ocp_versions.py      # OpenShift version API client
│   ├── jira_import.py       # Jira REST client
│   └── topic_router.py      # Research topic routing
├── templates/               # Jinja2 HTML templates
├── static/                  # CSS + JS
├── skill-base/              # Skill templates (Jinja2)
├── tests/                   # pytest test suite
├── scripts/                 # start.sh, stop.sh, tps.service
├── data/                    # SQLite database (gitignored)
├── output/                  # Generated skills (gitignored)
├── Dockerfile               # Container image
└── docker-compose.yml       # Container orchestration
```

## Generated Skill Structure

```
output/<partner>-rds-expert/
├── SKILL.md                         # Skill manifest (installable)
├── OPENAI.md                        # Project context
├── README.md                        # Installation instructions
└── reference/
    ├── <partner>-releases.md        # Release mapping & operator pins
    ├── support-exceptions.md        # ECOPS knowledge base by domain
    ├── knowledge.md                 # Curated knowledge entries
    ├── partner-documents.md         # Learned document extracts
    └── response-template.md         # Response structure template
```

## Jira Integration

Each partner stores its own Jira configuration. Two modes:

- **MCP mode** — uses the Atlassian Rovo MCP server (no API token needed, requires MCP setup)
- **API Key mode** — direct Jira REST API with email + API token

Configure per partner via "Jira Settings" on the partner page.

## Dependencies

- **fastapi** + **uvicorn** — web framework and ASGI server
- **jinja2** — HTML and skill template rendering
- **httpx** — HTTP client for Jira API and document fetching
- **cryptography** — Fernet encryption for credentials at rest
- **python-multipart** — form data parsing
- **playwright** — browser-based auth capture for SharePoint
- **docling**, **pypdf**, **python-docx**, **python-pptx** — document content extraction
- **pytest** — test suite

No database server required. SQLite is used for all persistent storage.

## Concurrent Sessions

You can safely open multiple browser tabs or sessions against the same running TPS server — for example, working on two different partner topics side by side. SQLite is configured with WAL mode and a 5-second busy timeout, so concurrent reads and writes are handled transparently. There is no need to run multiple server instances.
