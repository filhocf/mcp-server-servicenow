# Security Policy

## Reporting a vulnerability

Do not open a public issue for a suspected vulnerability. Use [GitHub private vulnerability reporting](https://github.com/filhocf/mcp-server-servicenow/security/advisories/new) and include:

- affected version and component;
- reproduction steps or a minimal proof of concept;
- expected impact;
- any known mitigation.

Avoid including live credentials, browser-session files, personal data, or production ServiceNow records. The maintainers will acknowledge a complete report and coordinate remediation and disclosure privately.

## Supported versions

Security fixes target the latest released version. Upgrade before reporting behavior that has already been corrected in a newer release.

## Secrets and non-secrets

The following are **secrets** and must not be committed, logged, attached to issues, or shared between users: OAuth client secrets, passwords, API keys, static bearer tokens, captured cookies, CSRF tokens, browser-session files, and private CA material.

The following are **not product secrets by themselves**: the public repository URL, package name and version, ServiceNow instance hostname, OAuth client ID, tool names and schemas, CDP port number, system Chrome path, and public CA certificate chains. An organization may still classify instance names or operational metadata as confidential; follow local policy.

## Deployment guidance

- Use a least-privilege ServiceNow account and ACLs.
- Store secrets in environment injection or a secret manager.
- Keep TLS verification enabled; use `SERVICENOW_CA_BUNDLE` for a corporate CA.
- Protect browser-session files with the default `0600` permissions and remove them when no longer needed.
- Review and re-read drafts before using a one-use confirmation token for submission.
