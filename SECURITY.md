# Security policy

idea-lab runs hook scripts and agents with your own Claude Code permissions, and its guards (web, file, evidence) are
meant to block unsafe actions. A way around a guard is a security issue.

## Reporting a vulnerability

Please report privately through GitHub: **Security → Report a vulnerability** on this repository
(GitHub private vulnerability reporting). Do not open a public issue for a security problem.

Include what you did, what you expected the guard to block, what happened instead, and the plugin version
(`plugins/idea-lab/.claude-plugin/plugin.json`). A minimal input that reproduces it (a URL pattern, a tool call, a file
path) is the most useful thing you can send.

## Scope

In scope: bypasses of `guard-web.py`, `guard-files.py`, `scan-injection.py` or the evidence gate; hooks that fail open
when they should block; anything that lets an agent write outside `idea-lab/`, read secret files during a run, or fetch
internal addresses.

Out of scope: prompt-level behaviour the README already lists as not hook-enforced (for example, whether agents keep
their work independent), and novel prompt-injection phrasing the pattern scanner does not catch, which the README
documents as a known limit. Reports of these are still welcome as ordinary issues.

## Supported versions

Only the latest release on the default branch receives fixes.
