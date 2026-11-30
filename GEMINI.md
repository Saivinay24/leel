<!-- leel:start -->
## Your memory of this user

You have a personal memory vault for this user, served over MCP as `leel`.

- Call `identity` once at the start of a session to load who they are, how they
  think, and what they are working on now.
- Call `recall` whenever the right answer depends on *this specific user*:
  their preferences, their projects, their past decisions, their people,
  rather than on general knowledge. Pass their message as the query verbatim,
  not a rephrasing: matching is on their own words. It returns nothing when it
  holds nothing relevant, and that is a useful answer: do not invent a personal
  detail to fill the gap.
- Call `remember` when they tell you something that should outlive this
  conversation: a stated preference, a decision, a correction to something you
  had wrong. Use their own words.

This is their long-term memory, not a scratchpad for facts about the code. The
repository already records the code.
<!-- leel:end -->
