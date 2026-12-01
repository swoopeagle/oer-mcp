# CONTEXT - OER MCP

## 2026-12-01 - tutor-readiness test (no code changed)

**Full write-up lives in the StandardGraph repo: `~/projects/standardgraph/docs/tutor-readiness-2026-12.md`; probe `scripts/tutor_readiness.py` there (modes `oer`, `oer-ncsa`).**
- **Release state:** published. Repo public, PyPI `oer-mcp` 1.1.0 = repo version, four DBs on HuggingFace (2026-07-15). Tree clean apart from an untracked `AGENTS.md`. This repo had no `CONTEXT.md` until today; `CLAUDE.md` "Key facts" holds the build history.
- **Tested as a kid tutor's content source** (5 rabbit holes, grade bands K-5 / 6-8 / 9-12, all four DBs from `data/`, local Ollama): maths works end to end (`fetch_for_standard CCSS.MATH.6.RP.3.c` -> OpenStax percent examples + IM Grade 6 lessons, 17 ms). Science and social studies return nothing usable below high school.
- **Bug found, not fixed:** `search_content` in `packages/server/src/oer_server/queries.py` concatenates each DB's ranking and calls `_rrf([merged])` on that one list, which keeps concatenation order, so core (all maths) always outranks ncsa. Science and social-studies chunks never surface unless a filter excludes core ("electric circuits" returns NAEP maths items; with ncsa alone it returns College Physics "Ohm's Law"). Fix: fuse the per-DB lists by rank.
- **Slow by default:** `OLLAMA_BASE_URL` defaults to the fleet link-local address, so on any other machine every search waits the 3 s timeout (measured 3.0-3.4 s, twice running) then falls back to keyword. With a reachable Ollama: median 53 ms, first call 789 ms.
- **Content floor:** science = 7 OpenStax college texts tagged `9-12`/`college`; NGSS alignments cover 111 standards, 7 below middle school; C3 covers 48. Those alignments are raw embedding, never verified (only CCSS got the verify pass).
- **ID spellings:** `CCSS.MATH.6.RP.A.3` (official) gives a silent 0 from `fetch_for_standard` and `unknown_standard` from `check_coverage`; StandardGraph's own form `CCSS.MATH.6.RP.3` works.
- **Next, if the tutor idea goes ahead:** the merge fix, the embedder default, both ID spellings (all small); then K-8 science and social-studies sources, which is the large one and needs a licence read per source.
