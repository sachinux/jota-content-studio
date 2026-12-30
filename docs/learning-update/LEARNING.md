# JOTA Content Studio • Explore → Learn → Create • 1.2

This is an additive change for a project already under development. It supersedes earlier instructions requiring a product or goal for exploration or learning. Preserve the restrictions on claims, data use, no purchases, no deployment, and the existing creation workflow. Keep all earlier reviews readable. Back up the database before schema changes.

## 1. Explore freely

Opening question — “What caught your attention today?” Primary action — Discover videos. Secondary — Save a Reel. Offer Learnings and Create for JOTA as independent destinations. No signup screen or goal gate.

- Discover runs a bounded search on explicit click with no required inputs. Mix at least three interests beyond food. Rotate searches using the supplied starter queries. Include a familiar topic, an adjacent topic and a wildcard. Let the user opt into a topic or change language. Avoid using brand fit to filter learning references.
- Use provider ordering for separate Popular and Recent results. Interleave unique candidates by query. Show platform, creator, title, link, date and raw public metrics where available. No invented views, trend label, hidden saves, growth, retention or combined performance score. Show partial errors. Do not treat one hit as an emerging trend.
- Save a Reel accepts an Instagram Reel link directly from Copy link. Support YouTube share links too. Validate exact hosts and video identifiers without fetching arbitrary URLs. Strip tracking parameters. Store a private bookmark with an optional reaction. No notes required. Repeated saves reopen the same entry and allow multiple learning sessions. Never pretend the app sees personal feed history.
- Capture is independent of public discovery. For a Mac-only localhost app, use the Instagram web link or transfer the link from phone. Never expose localhost to the internet to enable sharing.

## 2. Learn through observation

Show the original source link and ask only one question at a time. Allow skip. Capture one or more reactions in plain language.
- I stopped scrolling / watched to the end / watched again / laughed / got emotional / got curious / shared / saved / wanted the product / liked it but don't know why / moved on.
- These are self-reports. They describe this viewer, never aggregate audience behaviour or a platform KPI.
- Optional prompts — What happened first? What did you expect next? Which moment changed your feeling? What did you hear? Who came to mind? Ask the most useful missing question first.
- If there is only a link and a reaction, give a small observation exercise. For example “Watch the first two seconds muted. What made you stay?” Never invent the opening, story or audio. Let the user return later with observations. One complete note is enough to request a learning card.
- Export exports/learning/<session_id>/packet.md separately from creative exports. Include Learning-Prompt.md, Learning.schema.json, local reference ID, session ID, consented first-person observations, self-reported reactions, independently supplied authorised materials and up to three user-approved lessons. Do not export credentials, unrelated notes, URLs with tracking data or provider API data. No AI request is automatic. Show “Ready for Claude Code” and a Copy instruction button. User controls this handoff.
- Import lesson.json from the matching folder or accept pasted JSON. Check schema, identifiers, evidence and user approval before saving. If evidence is insufficient, require a follow-up question and no unsupported observations. Return to the same entry for additional notes. Distinguish “what I saw”, “what might explain it” and “what to try”. Each lesson should teach one reusable technique in plain English. User can agree, correct, reject or save it.
- Store ID, source platform and permitted identifier, observation, reaction, technical device, proposed purpose, alternative explanation, exercise, verdict, time and parent version. Allow editing, removal and export. Separate private observations from approved knowledge. Use SQLite and transactional migrations. Preserve old idea records and drafts.

## 3. Build my own model

The library groups reviewed lessons by emotion, hook, story structure, sound, pacing, relationship and likely purpose. Show examples and counterexamples. Summarise only my own observations, never infer that everyone behaves like me. After three distinct reviewed examples, offer a tentative recurring pattern with the count and supporting local IDs. This is an editorial rule, not statistical proof. Keep neutral and disliked examples to reduce selection bias. Allow “show something different”.

## 4. Transfer a lesson to JOTA

“Try this for JOTA” is optional. Carry forward the approved lesson and local reference ID. Suggest a goal with its reason, including the possibility that the creator had no sales objective. Require human confirmation of awareness, attention, product promotion or emotion before generation. Allow a different goal. For emotion ask for the feeling. Select a product here. Keep direct goal-driven creation available separately.

Compare the first impression, turning point and emotional payoff against the new occasion. Make the product earn its role. Use the existing 50 formats and brand rules. Return up to five hooks and three ideas with one medium each. Explain how the chosen goal is served. Preserve static composition and caption requirements, video timing, mood, genre, BPM, search terms, cue timing and ambient fallback. Do not copy the source. Do not turn the creator's lesson into a lecture for JOTA's audience.

## Release gate

1. New install → Discover without goal, product, manual link or query. Verify a real live URL and report count and time. No key means unverified. Do not silently substitute examples.
2. Save a Reel with no metadata. Select “I liked it but don't know why”. No guessed visual claims. Complete an observation, import a lesson and reopen it after restart.
3. Decline a suggested goal and keep learning. No creative packet should be created. Accept a different goal later and confirm it persists in the creative output.
4. Test new and existing databases, duplicate links, conflicting IDs, offline, rate limit, hidden counts, partial failure and invalid JSON. Existing approved ideas must survive migration.
5. Do not call a dataset import live Instagram discovery. Separate provider readiness, live search, imported data and personal bookmarks in the status UI.
