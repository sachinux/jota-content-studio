# Discovery and reference ranking

Read YOUTUBE_API_KEY locally. Use official YouTube Data API v3 search.list on a deliberate click with type=video, videoDuration=short, regionCode=IN, publishedAfter, order=viewCount and maxResults=25. Batch videos.list for duration, snippet and statistics and channels.list for public subscriber counts. Filter to 180 seconds or less. Label as short video candidates. Duration alone cannot confirm a Short. India availability does not prove an Indian audience.

Offer 7 and 30 days and one editable query per search. Suggest Indian office humour, gully cricket, Indian household comedy, street food, chai break, friendships, fitness, food ASMR and daily frustrations. Cache across UI reruns. Refresh known IDs without a new search. Handle invalid credentials, quota errors, timeouts, unavailable videos, empty results and hidden counts. Never substitute dummy data. Instagram stays manual.

### 4. Explainable ranking

Initial editable experiment, not a probability of going viral

- 30% average views per hour = views / max(age in hours, 1). Label lifetime average. With two snapshots at least an hour apart separately show change in views / elapsed hours. Never claim acceleration from one observation.
- 25% views / public subscriber count when positive. Today's subscriber count may differ from the count at publication.
- 20% public engagement = (likes + comments) / views. Require both counts and positive views. Never infer shares, watch time or saves.
- 15% recency = max(0, 1 − age in hours / selected window in hours).
- 10% JOTA fit = optional human rating from 0 to 5 divided by 5. Consider natural product use, emotional relevance and ease of shooting.

Convert the first three metrics to percentiles within the same platform, topic and time window. Use (average rank − 1)/(count − 1) ascending with ties averaged. Omit metrics with fewer than five valid observations. Score = 100 × sum(weight × value) / sum(available weights). Display coverage and raw inputs. Require the views/hour percentile and at least one other public performance percentile. Otherwise show “Insufficient comparison data”. Keep unranked videos selectable. Never compare platforms on one leaderboard.

## When information is missing

Keep null distinct from zero. Never treat missing views as a denominator. Provide a separate review queue for unranked posts, including manual Instagram references. Show available likes, comments, saves, shares, reposts, publication age and source of each figure. Accept owner-reported metrics manually. With views, show separate like, comment, share and save rates per view where available. Clearly label denominators.

If views are absent, show likes and comments relative to the same creator's median at similar age only with at least five prior comparable posts and a positive baseline. Otherwise show raw counts and evidence gaps. Never merge these with the main score. Comment themes can suggest intent, never observed shares or bookmarks. Compare independent creators using the same format across equal windows before describing growth. No trend conclusion from a single example. Automating creator histories, comment analysis and trend detection is deferred.

Every score is for choosing what to inspect. It must never determine which JOTA idea wins. A manual link with good viewing notes is eligible even with no metrics.
