# The ten-question version

`INTERVIEW.md` has 137 questions. It produces a better clone, and almost nobody
finishes it. This is the short one: **ten questions, about twenty minutes**, and
you can stop after the first three sections and still have something that
behaves like you.

Every question is optional. Write `skip` and move on: a skipped question costs
you the facts it would have produced and nothing else. There is no completeness
score and nothing downstream checks whether you answered everything.

**Do the free part first.** If you have used Claude Code before, you already
have months of your own decisions on disk:

```bash
python3 -m leel backfill              # what's there; writes nothing
python3 -m leel backfill --apply      # capture it
```

That costs zero questions and is a better source than any interview, because it
is what you actually did rather than what you say you do when asked. Then come
back here and answer the things transcripts cannot show: who your people are,
what you will not do, and how you want to be written as.

---

## How to answer

Copy this file, write under each question, save it anywhere:

```bash
cp docs/QUICKSTART.md my-answers.md       # from a clone
python3 -m leel onboard --template my-answers.md   # or this, from a pip install
# ...answer...
python3 -m leel check-extractor            # confirm extraction can run
python3 -m leel onboard my-answers.md      # dry run, writes nothing
python3 -m leel onboard my-answers.md --apply
python3 -m leel onboard --approve-identity # after you read the drafts
```

Write the way you talk. Do not clean it up. Typos, fragments, and swearing are
signal: the register you write these answers in is the register your clone will
write in, so a stiff answer produces a stiff clone. Concrete beats general
everywhere: one real argument you had is worth more than a paragraph about how
you handle conflict.

Nothing here is sent anywhere. Extraction runs through your own already
authenticated `claude` CLI, on your machine. See [SECURITY.md](../SECURITY.md).

---

## 1. Right now (feeds: projects/, goals/)

This is the section that goes stale fastest and matters most day to day. It
becomes `now.md`, which loads into every session.

1. What are you actually working on right now? For each thing: what it is, why
   you started it, what "done" looks like, and what is currently blocking it.
   Include the dead ones you have not admitted are dead.

2. What are you trying to be true in a year that is not true today? Career,
   money, health, relationships, skill, whatever is real, not what sounds good.

## 2. Your people (feeds: people/)

The single highest-value section. An agent that does not know who your people
are will confidently write to your co-founder the way it writes to a stranger.

3. Who comes up constantly in your life and work? For each: who they are to
   you, what they are actually like, what you are working on together, and what
   you would never say to them.

## 3. How you decide (feeds: identity, eval/)

Skip everything else before you skip this one. It is what makes a clone make
*your* call rather than the median call.

4. Describe two recent decisions where the obvious answer was wrong and you did
   something else. What did you see that the obvious answer missed?

5. When you are stuck between two good options, what actually breaks the tie:
   not what you would say in an interview. Speed, cost, who it affects,
   reversibility, whether it is interesting, something else?

6. What do you always say no to? Kinds of work, kinds of people, kinds of
   requests. Be specific enough that an agent could apply the rule.

---

*The rest is optional. Stopping here gives you a working clone.*

---

## 4. How you write (feeds: identity, output register)

This is the section that produces the "wait, that actually sounds like me"
moment, and it does it from examples rather than description.

7. Paste four or five things you have written to other people. Real ones:
   messages, emails, a commit message, a post. Yours only, no replies. Mix
   registers: something casual, something formal, something written while
   annoyed.

8. What in AI-written text makes you wince? Words, punctuation, structures,
   openers. Name them exactly, because these become hard rules.

## 5. How you build (feeds: procedures/)

9. What is your stack, and what are your non-negotiables when you build? The
   rules you apply without thinking about them, and how you know a piece of work
   is actually finished rather than nearly finished.

## 6. Hard lines and blind spots (feeds: identity)

10. Two things: what must this never do or say on your behalf, no matter who
    asks, and what are you genuinely bad at, where you would rather be pushed
    back on than agreed with?

---

## What happens next

`--apply` splits your answers into one capture per section, runs them through
the ordinary consolidation pipeline, and writes what survives. Two things worth
knowing about that pipeline, because they are the reason to trust it:

**Every candidate fact must quote your own words.** Extraction cannot invent a
fact about you and attribute it to nothing: a candidate with no grounding in
your text is rejected by the gate, not written with a caveat.

**`identity.md` and `now.md` are drafted, never installed.** They land in
`proposals/` for you to read and edit. `--approve-identity` installs them only
after you have. No script writes your self-model.

Then check what it learned:

```bash
python3 -m leel recall "what am I working on"
python3 -m leel doctor              # what is wired, what is broken, the fix
python3 -m leel verify              # 38 numbered checks (from a clone only)
python3 -m leel tokens              # what this will cost you per session
```

If the vault is thin, it stays quiet: retrieval has a relevance floor and
injects nothing rather than injecting noise. It gets better as you work, because
every session is captured and folded in. The interview is a head start, not the
mechanism.
