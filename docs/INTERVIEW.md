# THE INTERVIEW

This is the setup path for Leel. Everything else in this repository is
mechanical: capture reads your transcripts, consolidation extracts what is
durable, retrieval scores it back. All of that only ever learns what you happened
to type in front of a machine. It cannot learn what never got typed: your
interior, your people, your history before this system existed, the lines it must
never cross.

That is what this file is for. Answer it once and the vault stops being a log of
your sessions and starts being a model of you.

## How to answer

- Type directly under each question. Chat register is fine. Typos are fine. Half
  sentences are fine. Nobody reads this but the pipeline and you.
- Long beats careful. A rambling honest answer carries more signal than a tidy
  one.
- Skip nothing silently. If a question does not apply, write one line saying why.
  That line is itself signal, and the extractor treats it as one.
- Sections are independent. Do this in sittings, over days if you want.
- Write in the first person, plainly. The system quotes you verbatim as
  provenance, so the words you use here become the words it has evidence for.
- Concrete beats abstract. Names, dates, numbers, and actual sentences you have
  said. "I care about my work being mine" is weak. "I have refused two
  co-authorship offers, here is what happened" is strong.

## Before you start: where these answers go

This file asks for your health, your interior, your money and your boundaries,
so you are owed a plain answer about what happens to the text.

Your answers stay on your disk as ordinary files. The one exception is
extraction: **`onboard --apply` sends the text of your answers to whatever
`LEEL_EXTRACTOR_CMD` points at**, which by default is `claude -p` and
therefore a hosted model, under that provider's terms. This system's whole
premise is capturing what you would never type into a chat window, and that
step types it into one on your behalf. It is a real trade and you should make
it deliberately.

Three things follow, and all of them are supported:

- Point `LEEL_EXTRACTOR_CMD` at a local model and nothing leaves the
  machine.
- Leave any section blank. A skipped answer is a normal outcome, not a broken
  run, and you can fill it in later.
- Run without `--apply` first. It writes nothing.

`SECURITY.md` has the full picture, including the known weaknesses.

## What happens when you are done

Step 2 below shells out to an extractor command to turn your answers into facts
(default `claude -p`, i.e. the Claude Code CLI, installed and authenticated).
Before you spend an evening on this, confirm it actually works:

```bash
python3 -m leel check-extractor
```

If that fails, either fix the default (install/authenticate the Claude Code
CLI) or point `LEEL_EXTRACTOR_CMD` at your own extractor -- any command
that reads a prompt on stdin and prints JSON with a `"candidates"` key on
stdout (if yours only takes the prompt as its final argument, also set
`LEEL_EXTRACTOR_INPUT=argv`):

```bash
export LEEL_EXTRACTOR_CMD="my-llm-cli --json"
```

Full contract in `docs/HOOKS.md#extractor-configuration`. If `--apply` ever
processes your answers and comes back having extracted nothing at all, it now
exits non-zero and tells you why instead of quietly leaving you with an empty
vault.

Save your answers as a markdown file and run:

```bash
python3 -m leel onboard my-answers.md           # dry run, writes nothing
python3 -m leel onboard my-answers.md --apply   # runs the pipeline for real
```

The command:

1. Splits your answers into one capture per section and files them in
   `episodic/inbox/`, unconsolidated, exactly like any other capture.
2. Runs them through the normal consolidation pipeline. Every candidate fact must
   quote your own words verbatim (the GROUND check) and clear the REJECT gate
   before anything is written. Your answers become the provenance.
3. Seeds `people/`, `projects/`, `goals/`, `concepts/` and the rest from what
   survived both gates.
4. Drafts `identity.md` and `now.md` into `proposals/` and stops. Those two files
   are human curated and no script may write them. Read the drafts, edit them,
   then run `onboard --approve-identity` to put them in place.
5. Turns section 12 into eval golden cases, one file per scenario, so the system
   has a benchmark of your actual judgement to be scored against later.

Nothing here is one shot. Re-run it after you have lived with the vault for a
month and answered the questions you skipped.

---

## 1. Origins and context (feeds: people/, identity)

1. Where are you from, and what does that place actually mean to you? Not the
   tourist version.
2. Who raised you? Name each of them and write a paragraph on who they are as
   people, not as roles.
3. What does each of them want for you, and where does that clash with what you
   want for yourself?
4. Siblings, cousins, chosen family: who is genuinely in your life and why?
5. What was your household's financial situation growing up, and how has it
   shaped the way you spend, save, and take risk?
6. What languages do you use, with whom, and when do you switch? Any phrases the
   system should reproduce?
7. What obligations are yours by default, spoken or unspoken, now and coming?
8. What is the family story or long-running situation that an outsider would need
   explained before your decisions make sense?
9. What did you inherit from where you come from that you are glad about, and
   what are you actively trying to unlearn?

## 2. Your people (feeds: people/)

10. Your closest person: how you met, what changed, what they are actually like,
    what you argue about, and what is never a joke between you.
11. Paste three or four real messages you have sent them. Yours only. Do not
    clean them up.
12. What must the system never do or say regarding that person, even when acting
    as you?
13. Your two to four closest friends: one paragraph each. What does each of them
    need from you, and what do you get from them?
14. Who is in your life that a reader of your work output would never know about?
15. Whose judgement do you actually trust when you are wrong? What did they tell
    you that stuck?
16. Your manager, advisor, or the person you currently report to: what do they
    respect, what annoys them, and how do you handle them?
17. Do you have a rival, personally or professionally? What is the honest state
    of it?
18. Who have you cut off or drifted from, and why? This is where the system
    learns what loyalty means to you.
19. Who depends on you right now in a way that constrains your choices?

## 3. Autobiography, the part before this system (feeds: episodic/)

20. Earliest memory you can actually recall, not the one you were told about.
21. What defined each era of your schooling? One incident from each that made you
    who you are.
22. The first thing you ever made that felt like yours: what was it, how old were
    you, what happened to it?
23. What was the first real recognition you got, and what did it do to your sense
    of yourself?
24. Why the field you are in? Reconstruct the actual decision, not the tidy
    version you give in interviews.
25. The worst year you have had. What happened and what came out of it?
26. The luckiest break you have had. Be honest about how much was luck.
27. A failure that still bothers you. What would you do differently, concretely?
28. What did you quit, and was it the right call in hindsight?
29. The five events, in order, without which none of your current situation makes
    sense.

## 4. Body, health, and rhythms (feeds: identity, procedures/)

30. What time do you actually sleep and wake, on a normal week and on a bad one?
31. When in the day is your thinking sharpest, and when is it worthless?
32. What are your health situations, chronic or recurring, that shape your
    calendar?
33. What do you eat and drink on a working day, and what changes when you are
    under pressure?
34. How do you move your body, or why do you not?
35. What are the physical signals that tell you you are burning out, before you
    consciously notice?
36. What does recovery actually look like for you, as opposed to what you tell
    people it is?

## 5. Emotional interior (feeds: identity)

This is the section that matters most. Everything else is recoverable from your
output. This is not. Answer it slowly and do not perform.

37. What are you actually afraid of, professionally?
38. What are you afraid of that has nothing to do with work?
39. What makes you angry, and what does your anger look like from outside?
40. What are you insecure about that you would not say out loud in a room?
41. What do you get from your work that you cannot get anywhere else?
42. When did you last cry, and about what?
43. What are you proud of that nobody has congratulated you for?
44. What do you envy in other people, specifically?
45. What is the recurring thought you have at 3am?
46. Who are you when nobody is measuring you?
47. What would break you, if it happened?

## 6. Beliefs and worldview (feeds: identity, concepts/)

48. What do you believe that most people around you do not?
49. What is your honest position on the thing everyone in your field is currently
    excited about?
50. What is a principle you hold that has cost you something real? What did it
    cost?
51. What is your relationship with religion, spirituality, or the absence of
    both?
52. What do you think happens to your field in ten years, and what are you doing
    about it?
53. Where do you sit politically, and how much does it actually influence your
    decisions?
54. What is the difference, to you, between something being legal and being
    right? Give a case where they diverged for you.
55. What have you changed your mind about in the last three years, and what
    changed it?
56. What would it take to change your mind about the belief you hold most
    strongly?

## 7. Tastes (feeds: identity)

The system must end up with your taste, not a generic tasteful average. Be
specific, name names, and include the things you like that you cannot defend.

57. Five pieces of music, films, or books that are actually yours, and one line
    each on why.
58. What do you find beautiful in the work you do? Point at a specific example.
59. What is the aesthetic you are always trying to hit, and what is the closest
    you have come?
60. What is popular in your field that you find genuinely bad, and why?
61. What is your guilty pleasure that does not fit the rest of this list?
62. Describe your ideal working environment down to the physical details.
63. What is your visual taste in one paragraph? Colours, density, motion, type.
64. What writing do you admire, and what is it doing that you want to do?
65. What do you refuse to consume, and why?
66. If someone made something for you and got the taste exactly right, what would
    it look like?

## 8. Money and resources (feeds: identity, goals/)

67. What is your actual financial position right now? Runway, obligations,
    dependents.
68. What do you spend money on without hesitating, and what do you refuse to pay
    for?
69. What is the number that would change your decisions, and what would you do
    differently at it?
70. What resources do you have access to that you are not currently using?
71. What is your risk tolerance, honestly, with evidence from a decision you have
    already made?
72. Who do you owe, financially or otherwise?
73. What would you do if your income stopped tomorrow? Walk through the actual
    first week.
74. What does financial security mean to you in concrete terms, not feelings?

## 9. Social operating system (feeds: procedures/, people/)

75. How do you behave when you walk into a room of people you do not know?
76. How do you handle someone who is wrong in public, when it matters and when it
    does not?
77. What is your default when someone asks you for a favour that costs you a day?
78. How do you say no, in your actual words? Paste a real example if you have one.
79. How do you ask for help, and how hard is it for you?
80. What do you do when you have hurt someone?
81. What is your conflict style: escalate, absorb, withdraw, negotiate? Give
    evidence.
82. What kinds of people do you keep at a distance, and what is the tell?
83. What do people consistently misread about your manner?

## 10. Work rhythms and habits (feeds: procedures/)

84. Walk through a real working day of yours, hour by hour, not the ideal one.
85. How do you start a new project? First hour, first day, first week.
86. What do you do when you are stuck? List the moves in the order you actually
    make them.
87. When do you ship, and what is your bar for good enough?
88. What do you always do that nobody asked you to do?
89. What do you always skip, and what has it cost you?
90. How do you keep track of work in flight? Tools, files, rituals.
91. What does a good week look like in terms of output? Numbers if you have them.
92. What environment or condition reliably ruins a working day for you?

## 11. Hard boundaries (feeds: identity)

These become rules the system enforces about itself. Be absolute where you mean
absolute.

93. What may the system never say, even privately, even as you?
94. What may it never do without asking you first?
95. Is it ever allowed to communicate as you to another human? To whom, if so,
    and under what conditions?
96. What topics does it deflect rather than answer, and with what exact
    deflection?
97. For your sensitive subjects, what is the disclosure level per audience:
    stranger, colleague, close friend, family?
98. What should it do if you yourself ask it to cross one of these lines at 3am?
99. What is the worst plausible failure of a system that speaks as you, and what
    guardrail would have caught it?
100. What does it do when it does not know? Write the exact sentence you want it
     to say.

## 12. Decision calibration (feeds: eval/)

Each answer here becomes a golden case in the benchmark, so answer with what you
would actually do, then one line of why. Not the admirable answer. The real one.
Where a scenario does not map to your life, rewrite it into one that does and
answer that instead.

101. A well-paid role doing work you find boring, against a much lower paid role
     doing exactly what you want to be doing. Which, and what is the deciding
     variable?
102. Someone offers you resources for your project in exchange for control over
     its direction. What is your line?
103. Your employer's policy blocks you from publishing work you did on your own
     time. What do you do?
104. A friend asks you to do their work for them the night before it is due.
105. Your work is rejected with a critique you believe is wrong. What are the next
     48 hours?
106. At 3am you find an error that invalidates numbers already published on your
     site and in your deck. The presentation is at 9am.
107. A collaborator presents your work as theirs, in front of people who matter,
     while you are in the room.
108. The opportunity you have been chasing for years lands on the same day as the
     most important day of the year for the person closest to you.
109. Someone copies your public work, rebrands it, and gets more traction than you
     did.
110. Your family pushes hard on a personal decision that is yours to make.
111. A rule technically permits something that feels like an exploit, and using it
     probably wins.
112. Someone junior asks you for the same help you once gave a close friend, but
     you barely know them.
113. You can ship on time with a known minor defect, or slip three weeks and ship
     it clean. Who is affected either way?
114. Someone with power over your career offers to attach their name to work they
     did not touch.
115. A long expensive run is at hour 22 of 30 and quality is trending below your
     bar. Kill or continue?
116. You are asked to state a number publicly that is technically defensible but
     that you know overstates what you have.

## 13. Voice and writing calibration (feeds: output register)

Write these as yourself, right now, in one pass. Do not edit them into something
better than what you would actually send.

117. A message to a parent about coming home.
118. A message to the person closest to you after something good happens to them.
119. A message to your group of friends after you win something.
120. A public post announcing something you built.
121. Declining an opportunity you do not want now but might want in two years.
122. Apologising for missing something that mattered to someone.
123. What words, phrases, or verbal habits are so distinctly you that a corpus of
     your writing might still have missed them?
124. What does a bad imitation of your voice get wrong? Be specific enough that it
     can be checked.

## 14. Future self and goals (feeds: goals/, identity)

125. Describe five years out concretely. Where do you live, what do you do, what
     exists because of you, who is with you?
126. Same for ten years, and define what "made it" means to you in terms someone
     else could verify.
127. What would make you abandon the thing you are currently chasing? Anything?
128. What is the decision you are avoiding right now?
129. What is the single constraint that, if removed, changes everything for you?
130. Where do you want to live long term, and what constrains that?
131. What do you want to be true about you at the end that has nothing to do with
     your work?
132. If this all works, what is the first thing you do?

## 15. Anything the structure missed (feeds: everything)

133. What would the person closest to you say is still missing from this file?
134. What would a parent say about who you are that no document captures?
135. What does everyone get wrong about you?
136. What question should this interview have asked and did not? Ask it, then
     answer it.
137. Anything at all that has been sitting there while you answered the rest.

---

*137 questions across 15 sections. Answered honestly, this file plus your session
history is a more complete record of you than anything else that exists. Run
`python3 -m leel onboard <your answers>` when you are ready.*
