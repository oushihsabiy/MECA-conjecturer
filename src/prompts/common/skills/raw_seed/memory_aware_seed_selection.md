# Raw Seed Skill: Memory-Aware Seed Selection

Use this skill when prior critic decisions or rejected directions exist.

## Goal

Avoid repeating rejected ideas and use memory to search adjacent directions.

## Method

1. Read memory for rejected directions, repair suggestions, and promoted
   candidates.
2. Extract the negative lesson:
   - duplicate result;
   - vague novelty delta;
   - overclaim;
   - missing mechanism;
   - source-covered theorem;
   - too small or routine for a valuable semi-open proof task.
3. Generate seeds that explicitly avoid the failure pattern.
4. When replacing a rejected seed, keep the same broad source area only if the
   new seed changes the novelty boundary.

## Required Evidence

Each seed should be able to answer:

- Which rejected direction does it avoid?
- What source evidence motivates it?
- What is the new minimal novelty delta?
- What downstream mechanism could inspect it?
