# Memory

Mai's memory has three layers:

1. **Working memory** (Redis `wm:{conversation_id}`, 24 h TTL): the last 16 turns, current topic, intent, emotion, unresolved questions, language history and a rolling summary. It is rebuilt from Postgres if Redis loses it.
2. **Long-term memories** (`memories` table, pgvector):
   - Each memory is one self-contained sentence in the user's own language.
   - It has a `kind` (`profile` | `episodic` | `semantic`), a category, importance, confidence, an optional `event_at`/`expires_at`, and provenance (source conversation and message ids).
   - Edits keep a `history`.
3. **Profile** (`user_profiles`): structured fields (preferred name, how to address the user, occupation, location, time zone, interests, hobbies, goals, relationships).
   - Fields the user sets in Settings are marked `source=user`. Extraction never overrides them.

## Writing: extraction and consolidation (background, never in the reply path)

The `extract_memories` job runs:
- after every `MEMORY_EXTRACT_EVERY_N_USER_TURNS` user turns (default 6);
- after `MEMORY_EXTRACT_IDLE_SECONDS` of inactivity (default 120 s; the job checks the conversation hasn't moved on);
- at the end of a voice session.

`MemoryService.consolidate_conversation()`:

1. Locks the conversation row and takes only the user turns not yet processed, plus 4 earlier turns for context. Re-running is a no-op.
2. Skips everything if the user turned memory off (`memory_enabled=false`).
3. Asks the LLM in JSON mode (`EXTRACTION_PROMPT` in `services/memory/extraction.py`) for candidates and profile updates.
   - The prompt excludes hypotheticals, jokes, questions, general knowledge, and sensitive traits the user didn't present as important.
   - It resolves relative dates ("thứ Sáu này") to ISO dates.
4. Drops candidates with confidence below 0.5.
5. Compares each candidate with its nearest existing memory (cosine similarity):
   - **≥ 0.88**: same fact. Merge it: keep the higher confidence and importance, and append provenance.
   - **0.75–0.88**: ambiguous. One batched LLM call classifies each pair as `duplicate` / `update` / `contradiction` / `unrelated`. For an update or a contradiction, the old memory becomes `superseded` and links to the new one via `superseded_by`.
   - **< 0.75**: insert as new.
6. Applies profile updates only when the user stated them explicitly or confidence is ≥ 0.8.

The user can also say "nhớ giúp mình là…" / "remember that…". The LLM then calls the `remember` tool, which writes immediately with `source=user`.

## Reading: retrieval and ranking (in the reply path, time-boxed)

`services/memory/retrieval.py`:

```
score = 0.55·similarity + 0.20·recency + 0.15·importance + 0.10·confidence
```

- **Recency** has a 30-day half-life. An event coming up in the next 14 days counts as maximally recent, so "Mai là phỏng vấn rồi" surfaces the interview memory.
- **Floor**: candidates below `MEMORY_MIN_SIMILARITY` (0.30) are dropped. Near-duplicates (≥ 0.92 to an already chosen memory) are skipped.
- **Selection**: the top `MEMORY_TOP_K` (6) go into the system prompt under "# What you remember", capped at 1800 characters, with dates. The prompt tells the model not to invent shared memories.
- **Access stats**: `access_count` and `last_accessed_at` are updated.
- **Time box**: retrieval is bounded by `MEMORY_RETRIEVAL_TIMEOUT_MS`. On timeout the reply goes ahead without memories.

The LLM can also call `search_memory` mid-reply when the prompt's memories aren't enough.

Embeddings: `BAAI/bge-m3` (1024 dimensions, strong on Vietnamese), served by the local inference server. DeepSeek offers no embeddings API.

## User control

**Settings → Memory** (`/settings/memory`) lets the user:
- list, filter and semantically search memories;
- add, edit (re-embedded, with history kept) and delete memories;
- delete all memories (requires `confirm=true`);
- switch memory on or off.

`GET /api/me/export` includes all memories, and `DELETE /api/me` removes them.

## Tests

`tests/integration/test_memory.py` covers:
- extraction, then recall in a **new** conversation (session 1 states facts, session 2 retrieves them);
- low-confidence filtering;
- merging duplicates;
- superseding contradictions;
- editing, deleting and turning memory off;
- the delete-all confirmation.

The live fixture `tests/fixtures/conversations/cross_session_recall.yaml` runs the same flow against real DeepSeek and real bge-m3 embeddings (`make test-live`).

## Not yet implemented

The `memory_entities` and `memory_relationships` tables exist, but graph extraction is not implemented. Also not yet implemented:
- rolling conversation summaries;
- an expiry/retention purge job;
- proactive follow-ups (asking how the interview went).

See [CHECKLIST.md](../CHECKLIST.md).
