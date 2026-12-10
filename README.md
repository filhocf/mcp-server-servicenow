<!-- mcp-name: io.github.filhocf/mcp-server-servicenow -->

# ServiceNow MCP Server

A FastMCP server for ServiceNow with 46 tools, five resources, safe operational workflows, and authentication for both service accounts and federated human sessions.

## Requirements

- Python 3.11 or later
- Access to a ServiceNow instance
- OAuth application credentials for unattended use, or a **system-installed Google Chrome/Chromium** for federated browser login

The browser-session mode deliberately does not download a browser. This works in corporate environments where proxies block Chromium downloads. Set `SERVICENOW_CHROME_BINARY` if Chrome is not on `PATH`.

## Installation

```bash
pip install mcp-server-servicenow
```

From source:

```bash
git clone https://github.com/filhocf/mcp-server-servicenow.git
cd mcp-server-servicenow
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Authentication

### OAuth2 client credentials

Use this mode for unattended service-to-service operation with a least-privilege OAuth application and integration user:

```bash
export SERVICENOW_INSTANCE_URL="https://your-instance.service-now.com"
export SERVICENOW_AUTH_TYPE="oauth"
export SERVICENOW_CLIENT_ID="your-client-id"
export SERVICENOW_CLIENT_SECRET="your-client-secret"
mcp-server-servicenow
```

The default token endpoint is `<instance>/oauth_token.do`. The client secret must come from a secret manager or environment variable, never a committed file.

### Federated browser session

Use this mode when access requires corporate IAM, Microsoft SSO, or MFA. Install Chrome/Chromium through the operating system, then capture a session interactively:

```bash
export SERVICENOW_INSTANCE_URL="https://your-instance.service-now.com"
export SERVICENOW_AUTH_TYPE="browser_session"
servicenow-mcp login --instance-url "$SERVICENOW_INSTANCE_URL" --auth-type browser_session
servicenow-mcp auth-status --instance-url "$SERVICENOW_INSTANCE_URL" --auth-type browser_session
servicenow-mcp --instance-url "$SERVICENOW_INSTANCE_URL" --auth-type browser_session
```

Complete the federated login and MFA in the Chrome window. The session is stored at `~/.config/servicenow-mcp/session.json`.

### Browser-session security model

- The session file and capture lock use mode `0600`; the containing directory uses `0700`.
- An exclusive lock prevents simultaneous captures from overwriting session state.
- Only cookies for the configured ServiceNow host are retained.
- The real browser User-Agent and CSRF token are bound to the session.
- TLS verification stays enabled. Configure `SERVICENOW_CA_BUNDLE` for a corporate CA; the implementation never uses `verify=False`.
- Treat the local session file as sensitive authentication material and do not copy it between users or machines.

## Safe ticket submission

For catalog requests, create a reversible draft, read it back, obtain the one-use `confirm_token`, and only then submit it. Incidents must be created through the configured record producer. Changes require implementation, risk/impact, backout, and test plans plus a valid UTC start/end schedule.

## PRONTO compatibility aliases

Aliases are thin delegates: validation, authorization, confirmation, and ServiceNow ACL enforcement stay in the real domain tool.

| Alias | Real tool | When to use |
|---|---|---|
| `pronto_get_ritm_status` | `ticket_get` | Read the current status and operational fields of a RITM or ticket. |
| `pronto_list_drafts` | `ritm_search` | List catalog requests that are still drafts. |
| `pronto_read_draft` | `ritm_draft_read` | Re-read a draft and obtain its one-use confirmation token. |
| `pronto_save_draft` | `ritm_draft_create` | Save a reversible catalog request before review. |
| `pronto_order_draft` | `ritm_draft_submit` | Submit a reviewed draft with its `confirm_token`. |
| `pronto_create_incident` | `incident_report` | Register an incident through the configured record producer. |
| `pronto_create_change_baseline` | `change_create` | Create a change after supplying four plans and a UTC schedule. |
| `pronto_list_my_tickets` | `my_tickets` | List tickets assigned to or requested by the authenticated user. |
| `pronto_comment` | `ticket_comment` | Add a customer-visible comment or an internal work note. |

## Capabilities

The server includes Table API operations, incident/change/catalog workflows, ticket search and comments, CMDB, update-set administration, aggregation, resources, and the nine aliases above.

## Development

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest -q
.venv/bin/ruff check src/ tests/
.venv/bin/ruff format --check src/ tests/
```

CI runs tests on Python 3.11, 3.12, and 3.13 for every push and pull request, with separate lint and format gates.

## Security

See [SECURITY.md](SECURITY.md) for private vulnerability reporting and guidance on product secrets.

## License

[MIT](LICENSE)
