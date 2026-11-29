# Turn handwritten iPad feedback into refactoring prompts

Attach the marked-up PDF or page images, then paste the prompt below.

```text
Read my handwritten iPad feedback and turn the changes I requested into
prompts I can give to a coding agent to refactor the architecture.

Read each marked page visually. Follow arrows and margin notes to the
text or diagram they refer to. Use the printed material for context.
If a note is unreadable, ambiguous, or conflicts with another note, cite
its location and ask me a specific question. Continue with the clear notes.

Group notes that request the same change. Give each prompt a short title
and its own code block, with prerequisite changes first. Inside each block,
include enough context for the coding agent to work without the attachment.

- Identify the marked page or image and the affected section or component.
- Describe the requested change and preserve any constraints I wrote down.
- Give the agent a concrete way to verify that the result matches my note.

Return the prompts followed by any open questions. Leave the refactoring
itself to the coding agent.
```
