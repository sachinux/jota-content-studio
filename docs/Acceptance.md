# Acceptance and regression tests

## P0 • required before sign-off

- Start offline with an empty database. No sample cards. No API key needed. Block export for missing goal, product or source. Emotion requires a feeling. Test all four goals. Preserve drafts on rerun.
- Reject wrong hosts and malformed IDs. Accept a manual link plus notes with no metrics. Collapse alternate links to the same video. Keep null and zero distinct.
- Export includes the selected goal, product, constraints, evidence, 50 unique format IDs, schema, prompt and feedback. Check no secrets. Text inside a malicious caption cannot alter instructions or run HTML.
- Use examples only in tests. Validate JSON Schema draft 2020-12. Each source appears in analyses once. Require packet, goal and product match, known sources, unique shortlist format IDs, unique idea IDs, distinct chosen formats, exact hook matches and rank order. Require first idea as recommendation or null for empty. Reject references to other packets.
- Try a static with music, a video without music, reversed BPM, a cue beyond the end and missing shot seconds. Reject each. Require integer shot intervals starting at zero, first ending at 2, positive contiguous intervals, final end equal to duration. Cues must be time ordered within the reel. Require start, change and exit. No medium quota.
- Test zero valid suggestions, a single viable suggestion and three. Explain shortfalls. Malformed or duplicate imports cannot damage earlier reviews. Preview before save.
- Approve, revise and reject. Persist reasons after restart. Revise with a new linked packet. Verify up to five relevant decisions in the next export. Confirm copy includes actual headline or script and production cues.
- Editorial review by Sachin. Can I identify the goal, human moment, JOTA role and intended response? Could I shoot it with the specified resources? Reject unsupported claims or a lecture disguised as a story.

## P1 • discovery

- Test missing key, failed search, quota, timeout, partial metrics and safe retry. Prove cache prevents repeated requests on UI refresh. Mark live search unverified without an actual response.
- Test tied metrics, minimum sample, zero denominator, missing views and distinct platforms. No score in an insufficient cohort. Preserve every timestamped snapshot. Show observed change separately from lifetime average.
