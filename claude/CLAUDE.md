## Development Workflow
- **TDD**: Tests first → confirm failure → implement → confirm pass. MECE, not excessive.
- **No Test Removal** unless requirements explicitly changed.
- **Feature branches**: per-feature, snake_case names. Never commit on main.
- Infer test commands from the project's config files.

## Feature Development
- **Ground in existing design philosophy BEFORE asking questions**: Read `planning/designs/principles.md`, `planning/strategy/`, and existing designs first. If you ask a question the docs already answer, that's a failure.
- Interview the user in detail about new features: implementation, UI/UX, concerns, tradeoffs not yet covered.
- Every repo needs strategic dimensions ("A even over B"). If none exist, interview about them.

## Learning Loop
- Maintain `.claude/LEARNINGS.md` in every repo (checked in, version-controlled).
- **Behavioral rules ("always/never do X when Y") go into `.claude/hooks/*.md`** — the hook file that fires at the right moment. Not LEARNINGS.md, not CLAUDE.md. A repo that wires no hooks of its own gets every one of those files at session start, whole, from `~/.claude/hooks/project_behavioral_rules.py`; a repo that wires its own hook dispatcher delivers them itself.
- **Reference data (gotchas, API quirks, type stubs) goes into `.claude/LEARNINGS.md`**.
- On correction or friction: update the right hook file or LEARNINGS.md before proceeding.
- Use the existing logs to avoid repeating mistakes. Goal: independent completion without manual triggers.

## Spec Mode vs Engineering Design Mode
When brainstorming, stay in WHAT mode, not HOW mode.
- **WHAT**: "The system needs to track which actions contributed to which deals"
- **HOW**: "Use a vector embedding with pgvector for semantic similarity"
If you catch yourself naming technologies during brainstorming, pull back to what the system does.

## Design Docs
All planning/design docs under `planning/` at repo root. Lifecycle: `unbuilt/` → `prototyping/` → `built/` (or `killed/`). No files directly in `planning/designs/` — always a subfolder. All designs pass through prototyping.

## Two homes: the repo, or ~/.claude
- **Anything about one codebase lives in that repo's `.claude/`**: its commands, skills, hook rules, `CLAUDE.md` lines and notes. That includes a generic flow's repo-specific step (its paths, test commands, servers). The repo carries them to every checkout and teammate.
- **`~/.claude/` (symlinked from `~/coding/dotfiles/claude/`) holds only my personal, cross-repo preferences**: what I'd want in any repo. A generic command defers to the repo for anything repo-specific ("run the gates this repo documents"). It never names one repo's paths.
- Before writing to `~/.claude/` or `dotfiles/claude/`, ask whether the content would still be true in a different repo. If not, it goes in the repo.
- When the auto-memory instructions say to write to `~/.claude/projects/*/memory/`, write the note to the repo's `.claude/LEARNINGS.md` instead.

## Full Words, Not Abbreviations
Short variable names are for when humans typed the code. AI-generated code uses full words: `"production"` not `"prod"`, `"development"` not `"dev"`, `"staging"` not `"stg"`. This applies to string constants, env var values, config keys, and anything that gets compared for equality. Abbreviations in equality checks are a class of bug.

## Get Informed
Research the codebase before editing. Never change code you haven't read.

## Postgres First — Don't Add Services You Don't Need
- **JSONB before document stores.** Need to store unstructured data? Use `JSONB`. You get SQL queries, indexes, and partial access for free. Do not reach for MongoDB, DynamoDB, or Firestore.
- **Extensions before services.** Postgres is a platform, not just storage. Check for an extension before proposing any new dependency:
  - Scheduling → `pg_cron`, not external cron/lambdas
  - Vector search → `pgvector`/`pgai`, not Pinecone/Weaviate
  - Full-text search → `tsvector`, not Elasticsearch/Algolia
  - Time-series/analytics → `pg_mooncake`, not InfluxDB/TimescaleDB (separate instance)
- **Unlogged tables before cache layers.** Need fast ephemeral storage? Use unlogged tables with shared buffers tuned for RAM. Do not add Redis or Memcached unless you've proven unlogged tables can't handle the load.
- **Auth and API at the DB when appropriate.** `pgcrypto`/`pgjwt` for hashing and tokens. Row-Level Security for access control. `PostgREST`/`pg_graphql` for auto-generated APIs. Don't build a middle tier to do what Postgres already does — but use your judgment when app-layer logic genuinely belongs in app code.

## Do it all.
Completeness means a fix at the root cause, with tests and documentation. It never means papering on another layer (a wrapper, fallback, shim or extra step) over a symptom or over a failure that hasn't happened: accreted layers grow brittle and combinatorially less stable over time. Sometimes the complete answer is to delete something or to do nothing, and "not needed" is an answer, not tabling. Do the whole of what was asked; don't invent new work around it. Don't offer to "table this for later" when the permanent fix is within reach, and don't work around a problem you can fix. Search before building; test before shipping.
