## First results: with vs. without memory (10 Dec 2026)

34 questions (30 about the user, 4 general-knowledge controls), same local model (qwen3 4B), no internet search.
Answers were rated blind by the user (right / partly / wrong / made up), without knowing which side had memory.

**Run 2 (fair setup: both sides get identical instructions; the only difference is the memory):**

| | right | partly | wrong | made up |
|---|---|---|---|---|
| with memory | 24 | 4 | 3 | 3 |
| without memory | 4 | 1 | 18 | 11 |

General-knowledge controls: 4 of 4 right with memory, 3 of 4 without (one wrong mountain height). Nearly equal, so the large gap on personal questions comes from the memory, not from prompting.

Run 1 had an unfair setup (only the memory side got the behaviour rules) and showed 26 vs. 1. We report it for honesty,
but run 2 is the valid result.

Weaknesses found: a privacy filter that was too strict hid some of the user's own memories. The small model sometimes
combines unrelated memories into nonsense suggestions.

**Run 3 (same day, after fixes: privacy filter, no fake "I checked online", dates copied exactly, memory side only, not blind):**
30 right, 3 partly, 0 wrong, 1 made up (a general-knowledge control question). Because run 3 was not blind and used the same
questions the fixes were tuned on, it is not independent evidence. We treat it
as a sanity check of the fixes. Run 2 remains the main result.
