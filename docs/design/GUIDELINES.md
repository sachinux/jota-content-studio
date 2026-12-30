# JOTA Content Studio • Visual and interaction guidelines

Design intent for the existing local app. This file governs presentation and workflow. Preserve the learning update, source permissions, data model, 50-format catalogue and creative contract. The PDF shows illustrative states. Never copy sample results into production.

## Design direction

Make this feel like a curated collection of moments and personal notes. Sachin is learning to notice what makes a video work. Let him watch, react and understand one thing before asking him to make a marketing decision. A saved observation is a successful session.

Use a quiet warm-white canvas, large media, short prompts and clear typographic hierarchy. Keep JOTA visible through its approved mark, dark forest ink and a single lime action. Lilac backgrounds distinguish an interpretation from an observation. Include a text label for both. Avoid KPI tiles at entry, decorative gradients, glass effects, persistent chat panels, fake trend scores and onboarding tours. Show actual permitted thumbnails or a neutral source tile. Never simulate playback if the link opens externally.

## Navigation

Explore is the default. Notebook holds Saved, Lessons and Ideas, with the last active tab remembered. Create is a direct route. Put Connections, Data and Help under Settings. Desktop uses a compact top bar. Mobile uses three labelled bottom destinations with settings in the header. Inside a focused task use Back, the reference title and a draft state. Restore scroll, filters, selected item and unsaved input on Back, including after a Streamlit rerun. Avoid stacking drawers or modal chains.

## Disclosure rules

| State | Immediately visible | Reveal on intent | Recovery or exit |
|---|---|---|---|
| Empty Explore | Discover videos, Save a Reel, compact source readiness | Topics, language, date range and connections | If offline keep Notebook and link capture usable |
| Populated Explore | Source, title, creator, play or open, bookmark, Popular or Recent | Why this appeared, query, date, raw metrics, filters | More results by explicit action. Keep scroll after return |
| Save a Reel | URL, Save, Cancel | Optional reaction after save | On duplicate open existing reference. Invalid link stays editable |
| Watch | Selected media or source link, provenance, React, Save | Technical details and source availability | Back returns to the same item. No autoplay with sound |
| React | One question, short multi-select choices, unsure option and Skip | More reactions, one optional prompt chosen from response | Save privately and leave. No reaction required |
| Unsure | One replay exercise and one optional note | More questions only on request | Save for later. Never infer scenes from the URL |
| Prepare lesson | Evidence summary, private notes to include, Prepare for Claude | Review included data, file path, manual paste route | Allow removing notes. Show local save and external handoff separately |
| Awaiting analysis | Ready for Claude Code, Copy instruction, Load lesson | File picker, paste JSON, validation detail | Leave and resume. No spinner for a human handoff |
| Lesson | One technique, what I noticed, possible explanation, Save lesson | Alternative explanation, replay exercise, possible goal and evidence | Correct, reject or save. Offer Try for JOTA after saving |
| Notebook | Saved, Lessons, Ideas, date and resume state | Search and filters, related notes and personal patterns | Offer edit, export, remove and undo. No automatic sharing |
| Create | Pick a goal, then a product. Show linked lesson if present | Feeling for Emotion, optional occasion, language, constraints and verified truths | Direct entry allowed. Let the user change the suggested goal before generation |
| Prepare ideas | Brief summary and selected sources, Prepare for Claude | Up to ten references and defaults for crew and location | If no reference, offer discovery with current brief preserved. Use the separate creative packet |
| Compare | First recommendation with reason, other titles, medium and intended effect | Up to five hooks, format rationale, source and evidence | Up to three ideas. If none fit, explain the blocking constraint |
| Production brief | Hook, concept, why it helps, Copy brief | Static layout and alt text OR reel shot list, sound cues, metrics and props | Approve, revise or reject. Retain versions and optional reasons |

## Interaction details

- Public discovery starts in one click with no marketing questions, required keyword or link. Clearly identify YouTube candidates, personal Instagram bookmarks and imported records. Show a warning next to the source when unavailable. Never hide unavailable sources, costs, incomplete evidence or required manual actions inside settings.
- Use up to four quick reactions plus the always-visible “I liked it but don’t know why”. Make uncertainty a normal choice. More reactions expands inline. A skip saves the reference without inventing a reaction. Example replay prompt — “Watch the first two seconds on mute. What changed?”
- A link and a reaction support a question. An observation supports a tentative explanation. Only say “I saw” for the user's own words. Label inferences “One possible explanation”. Record self-reports separately from source metrics. Do not generalise from one viewer.
- Keep the Claude Code step honest. “Copy instruction” copies text. “Load lesson” validates the matching local result. “Load ideas” opens a creative draft. Say “No result yet. Run the copied instruction in Claude Code, then return here.” Protect earlier versions from malformed or mismatched files.
- Use the goal labels “Remember JOTA”, “Stop the scroll”, “Want the product” and “Feel something” with the stable values awareness, attention, product_promotion and emotion. No preselection. A suggested goal must be confirmed. Ask “Which feeling?” only after Emotion. Use a separate product choice and a summary before exporting.
- Do not ask a beginner to pick one of 50 ad formats. Recommend a single medium for each idea and show why. Static needs one image direction and copy. Reels need a timed 15–25s script and music mood, genre, BPM, search phrases, cues and ambient option. A lesson can end with no output for JOTA.
- Personal patterns need at least three distinct reviewed examples. Show “You saved this pattern in 3 examples”, supporting entries and a counterexample if available. Avoid claiming audience-wide results.
- Feedback belongs beside the idea. Keep rejection reasons optional. On destructive removal offer Undo or confirmation. Preserve original and revised briefs.

## Layout and components

Use tokens.css as a reference only after review. Desktop at 1200px and above uses a 1200px maximum content width, 32px outer gutters and three or four media columns. At 768–1199 use two or three columns. Below 768 use 16px gutters and one focused column. A compact two-column browse option is allowed when labels and actions fit. Detail pages use media and one task side by side on wide screens. Keep the reading column within 65 characters. On mobile present one task at a time and preserve the reference in a compact summary when typing.

Use the approved logo asset if available. Otherwise use plain text for the application title. Sora 600–700 for headings, Outfit 400–600 for UI. Use system fallbacks offline. Body 16/24, controls 15/20, metadata 13/18, heading 32/40 desktop and 26/34 mobile. Use sentence case. Maintain 4px spacing increments, 12px controls, 16px media corners, 20px panels and minimal shadows. Use lime with forest text. Use dark outlines for selectable controls on white. Use deep lilac for text or focus, never small white text on the brand lilac. Keep selected states explicit with a check or label.

Components to reuse — AppHeader, SourceStatus, ReferenceTile, ReactionGroup, ObservationPrompt, EvidenceNote, ClaudeHandoff, GoalChoice, IdeaSummary, BriefDetail and DecisionBar. Use existing framework primitives before custom components. Use stable widget keys derived from record IDs and persist drafts across reruns. Do not style generated class hashes or remove native focus indicators.

## Quality checks

Test 360, 390, 768 and 1440px widths, 200% zoom, keyboard-only operation, visible focus, meaningful accessible names, logical reading order and screen-reader announcements for save, copy and failures. Aim for 44px minimum hit areas, 4.5:1 normal text contrast and 3:1 essential control boundaries. Allow long Hinglish text and wrap controls. Respect reduced motion. Use 140–200 ms for small reveals, no forced animation. Avoid fixed bars obscuring fields, safe areas or the last action. Ensure captions or text alternatives are available for app-authored media. Do not promise captions for third-party videos.

Verify first-run empty data, connected and disconnected sources, slow query, one source failing, empty result, stale cache, missing thumbnail, invalid link, no notes, duplicate reference, handoff pending, invalid return, saved success, app restart and no viable idea. In each state show what happened, what is preserved and one next action.
