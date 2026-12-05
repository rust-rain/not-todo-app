# Security

Not-To-Do stores personal tasks, so treat a deployed server like any private service.

## Running it safely

- Locally, `nottodo serve` binds to `127.0.0.1` and the MCP endpoint only accepts localhost hosts.
- **Before exposing it** (`--host 0.0.0.0`, Docker, a VPS), set `NOTTODO_API_TOKEN` to a long random
  value. Then every `/api` and `/mcp` call needs `Authorization: Bearer <token>`, the web UI asks for it
  once, and the calendar feed needs `?token=<token>`. The server warns if you expose it without one.
- Put it behind HTTPS (a reverse proxy such as Caddy or a platform that terminates TLS).
- The calendar URL contains the token: share it only with your own calendar.
- Agents write with an `actor` name, and every change is in the task history, so you can see who did what.
  The actor is not authentication: anyone with the token can write as any actor.

## Reporting a vulnerability

Please use GitHub's **private vulnerability reporting** (Security tab → "Report a vulnerability")
instead of a public issue, or contact the maintainer through their GitHub profile.
