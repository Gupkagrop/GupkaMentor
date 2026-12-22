# Upstream Skill Sources

> [!NOTE]
> **Назначение файла:** Реестр локальных скилов в `.agents/skills/` с точными upstream-репозиториями, путями и закреплёнными commit SHA для воспроизводимости и аудита безопасности. Все скилы скопированы как обычные директории (без symlink/junction) после статической проверки файлов.

| Skill | Upstream Repository | Subpath | Pinned Commit SHA | Files |
| --- | --- | --- | --- | ---: |
| `fastapi` | `https://github.com/fastapi/fastapi.git` | `fastapi/.agents/skills/fastapi` | `2d6a88492474311028f2e5d98b7995a6b3b7f114` | 10 |
| `vercel-react-best-practices` | `https://github.com/vercel-labs/agent-skills.git` | `skills/react-best-practices` | `18e8440f8e9eebe072fe1617bf19af957e942a97` | 76 |
| `copywriting` | `https://github.com/coreyhaines31/marketingskills.git` | `skills/copywriting` | `52e78c716af775e50b80f72025413872aa0b09b5` | 5 |
| `seo-audit` | `https://github.com/coreyhaines31/marketingskills.git` | `skills/seo-audit` | `52e78c716af775e50b80f72025413872aa0b09b5` | 11 |
| `llm-evaluation` | `https://github.com/wshobson/agents.git` | `plugins/llm-application-dev/skills/llm-evaluation` | `9b7e23a38c2224c4e5d04bcda73b690a529f9e97` | 2 |

## Audit Summary

- **Installed date:** 2026-12-22
- **File inventory:** 104 files across 5 skill directories (101 `.md`, 3 `.json`).
- **Executable scripts:** None (0 `.py`, `.sh`, `.bash`, `.ps1`, `.js`, `.mjs`, `.cjs`, `.ts`, or binaries).
- **Symlinks / junctions:** None (all directories are real NTFS directories).
- **Security checks:** No shell pipe payloads, no base64 decode patterns, no invisible/bidi Unicode or BOM characters, no webhook/telemetry exfiltration endpoints, and no prompt-injection strings found.
- **Documented CLI references (informational):** `pip install "fastapi[standard]"` / `uv add "fastapi[standard]"` in `fastapi/SKILL.md`; `npx svgo` example in `vercel-react-best-practices/rules/rendering-svg-precision.md` (and `REFERENCE.md`); unpinned `npx -y lighthouse` CLI doc note in `seo-audit/references/technical-seo.md`.
