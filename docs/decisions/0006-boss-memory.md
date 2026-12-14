# Boss memory

The owner approved persistent Assistant memory. Store notes in a new table keyed to the authenticated owner. The chat response proposes short notes. The separate Haiku call receives only enumerated signals. Confirm taught notes before using them. The owner can edit or delete any note. Existing Facts retain their confirmation flow.

The migration creates the memory table and its uniqueness constraint. Reversing it removes the saved memory. Roll back the application build independently of the schema to preserve it.

At 6,000 input and 1,000 output tokens, one Opus 5.5 request costs about $0.044 and one Fable 5.2 request about $0.088. Tool rounds add requests. A Haiku extraction with 1,500 input and 300 output tokens costs about $0.00030. The shared $5 daily and $40 monthly defaults also cover extraction. [Anthropic pricing, 14 December 2026](https://platform.claude.com/docs/en/about-claude/pricing).
