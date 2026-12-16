---
name: simplify-hashimoto
description: "Make one pass over the current diff for simplifications that leave net less code: drop over-defensive validation, over-generalized functions, one-use helpers, and low-value tests. Use after a change is working and before commit or PR, or when asked to simplify, slim down, or de-bloat a diff."
---

# Simplify (Hashimoto pass)

Do one pass through the diff and look for simplification opportunities that result in **net less code**. There may be none. If so, say so and stop.

## Scope

Use the files or diff the caller names. Otherwise use the current diff against the base branch (default `main`), including staged, unstaged, and untracked changes. Only touch lines the diff added or changed, plus code those lines make dead.

## What to remove

1. **Over-defensive validation.** A check is redundant when the same condition is already asserted earlier (caller, constructor, type, schema, parser), or when skipping it only produces an acceptable error downstream (a clear exception, a failed lookup, a type error at the boundary). Keep checks at trust boundaries: user input, network, disk, and other external data.
2. **Over-generalized functions.** Parameters, options, flags, generics, or extension points that only one call site uses with one value. Inline the value and drop the knob.
3. **Small one-time-use helpers.** A helper called once whose body is shorter or clearer than its name plus signature. Inline it at the call site.
4. **Redundant or low-value tests.** Tests that repeat another test's assertion with a different literal, test the language or a library instead of our code, assert on mocks of internal collaborators, or would never fail for a real bug. Keep one test per distinct behavior.

## Rules

- Every accepted change must reduce total lines. A change that only moves code or renames it does not count.
- Preserve behavior. Readability must not get worse; when inlining hurts clarity, leave it.
- Do not refactor, reformat, or edit comments outside the scope.
- Name the earlier assertion or downstream error when you remove a validation, so the reviewer can check it.

## Steps

1. Read the full diff and enough surrounding code to see callers and existing assertions.
2. List candidates under the four headings above. For each: file and line, what to remove, why it is safe, approximate lines saved.
3. Apply the candidates you are confident in. Skip any that need a judgement call the user should make, and list them as open.
4. Run the project's checks (tests, lint, type check) on the result.
5. Report: changes applied with the net line delta (`git diff --stat` before and after), candidates left open, and check results. If you found nothing, reply with one line: `No simplification opportunities found.`
