# JOTA Content Studio: first-time guide

Written for: you, on your first day, with no content or marketing background.

## What this app is

It helps you do four things:

1. **Find** interesting short videos without knowing what to search.
2. **Understand** why one worked, using what you noticed.
3. **Learn** and keep a personal library of techniques.
4. **Create** original JOTA ideas from what you learned.

## What it cannot do

| It cannot | Why |
|---|---|
| Watch a video by itself | Only when you click **Analyse this video**, and only YouTube. Gemini reads the video, the app never downloads it. Instagram videos and your notes flow rely on what you write. |
| Find Instagram reels by itself | Instagram has no free public list of trending reels. |
| Guarantee an idea will work | Gemini writes the ideas and the app checks the rules. Only your posted results show what works. |
| Post anything | It plans only. |

## Before you start (once, 5 minutes)

**Open the app.** Double-click `Open-JOTA.command`. A Terminal window opens and so does your browser. Keep the Terminal window open. Close it to stop the app.

**Add the YouTube key** (free). Without it, Discover shows nothing.
1. Open https://console.cloud.google.com/projectselector2/home/dashboard. Pick or create a project.
2. Open https://console.cloud.google.com/apis/library/youtube.googleapis.com and click **Enable**.
3. Open https://console.cloud.google.com/apis/credentials, then **Create credentials → API key**.
4. Click **Restrict key** and limit it to **YouTube Data API v3**.
5. In the app, on Explore, paste the key into the masked field and click **Save key**. Never paste the key into a chat.

**Add the Gemini key** (free, optional). Without it, the Gemini analysis is off and everything else works.
1. Open https://aistudio.google.com/apikey and create a key.
2. In the app, open Settings → Connections. Paste the key into the masked field and click **Save key**. Never paste the key into a chat.

## The two modes

The toggle is at the top right.

| | Automated (default) | Manual |
|---|---|---|
| Use when | You want the app to find things | You already have a link, or want a specific topic |
| You do | Click **Discover videos** | Same, plus **Save a Reel** and optional Filters: your own search, topic, interests, language, 7 or 30-day window |

## Your first session (about 15 minutes, five steps)

**1. Discover** (Explore)
1. Stay in **Automated**. Click **Discover videos**. The app plans a mix of emerging, personal, adjacent and unexpected searches, so you type nothing.
2. Each group says where its search came from. "AI suggestion. Not a verified trend" is a guess. "Verified source: YouTube chart" is YouTube's own ranking.
3. Open **Why this was picked** on a card. The score only helps you choose what to watch. It does not say what will work for JOTA.
4. Click **Open original** and watch one video.

**2. Learn from it**
1. The top videos are already being analysed in the background. Each card shows its state: Queued, Analysing, Validating, Ready, Partial analysis, Failed or Quota reached. The first analysis runs alone as a pilot. Click **Learn from this** to keep a video in your Notebook (it also starts an analysis if there is none). **Save for later** only saves it.
2. Read **Why this is interesting**, **What makes it work**, **What I can learn** and **How I could apply it**. OBSERVED means seen or heard, with a timestamp. INFERRED is an interpretation. UNKNOWN means not enough information.
3. Open **Scene timeline** and move the slider. The real video plays from that moment so you can check the timestamp yourself.
4. Click **Save to my library** on a technique you want to keep.
5. Add real comments under **Audience comments (optional)** and click **Run a fresh analysis** if you want audience evidence. Without comments, audience response stays unknown.

**3. Record how it landed** (Notebook, optional)
1. Click **New learning session**. Tap what applies. "I liked it but don't know why" is a normal answer. There is no wrong answer.
2. Instagram, or no Gemini key? Write what you saw in your own words, click **Ask for a learning card** (or **Ask for a full breakdown**), and paste the instruction into Claude Code. Then click **Load lesson.json from the packet folder**.
3. Choose **Agree**, **Correct it**, **Reject** or **Save privately**, then click **Save lesson**. After three examples under one tag, the Library shows a *tentative pattern*. That is a rule of thumb from your own taste, not proof.

**4. Create ideas for JOTA** (Create)
1. Click **Create ideas for JOTA** under an analysis (or **Not for JOTA** to teach the app what does not suit), or **Try this for JOTA** under an agreed lesson.
2. Open **Which goals fit JOTA?** It shows, for each goal, a line from Brand.md and what your own lessons, reactions and results say. Click **Use** on a goal, or choose another. The app never picks one for you.
3. Choose a product. For Feel something, name the feeling.
4. Go to tab **2 · Ideas** and click **Generate ideas with Gemini**. The ideas are checked against the JOTA rules and the 50 formats before you can save them. Click **Save to this packet**.
5. Prefer ChatGPT or Claude Code? Open **Use ChatGPT or Claude Code instead**, click **Export packet**, and load the returned file with **Load ideas.json from the packet folder**.

**5. Choose and track** (Create, tab 3)
1. Compare up to three ideas. Each has one medium: a static post or a reel.
2. Open the full production brief and copy it.
3. Choose **Approved**, **Revise** or **Rejected**, write why, then click **Record decision**. Revise makes a new linked packet.
4. After you post, open **After posting** under an approved idea. Add the metric, value, denominator and review window (about 48 hours). Leave unknown numbers blank. A blank means unknown and 0 means zero.
5. After three results for the same metric, the goal list and Discover start using what your posts measured. It is a small sample, never proof.

## Where your stuff lives

| What | Where |
|---|---|
| Your library, lessons, decisions | `data/jota.db` |
| Packets and results | `exports/` |
| Your YouTube and Gemini keys | `.env` |
| Gemini analyses and saved techniques | `data/jota.db` |
| Backups before upgrades | `data/backups/` |

## If something looks wrong

| You see | Do this |
|---|---|
| "Set YOUTUBE_API_KEY locally" | Paste the key as in the setup above. |
| HTTP 403 or quota messages | The key is wrong or restricted, or the daily free quota is used up. Wait and retry, don't spam the button. |
| "Review queue" with no ranked items | Too few results to rank. Click Discover again, or switch to Manual and type your own search. |
| Import failed | Read the listed reasons. Nothing was saved. Ask Claude Code to write the file again. |
| "Gemini free quota is used up" | Wait. The free quota resets daily. Saved analyses open without using quota. |
| "Gemini could not open this video" | It may be private, age-restricted or removed. Try another video. |
| Analysis failed the checks | Nothing was saved. Click the button again. |
| App won't open | Run the command in `README.md`, or check that port 8501 isn't used by another app. |

## Rules to remember

- Gemini reads only the first 3 minutes of a YouTube video. Check its timestamps in the player before you trust them.
- INFERRED and RECOMMENDED points are guesses and suggestions. They are not proof that something will work.
- Without comments there is no evidence of how people reacted.
- Hidden counts are shown as unavailable, never as 0.
- The app stores no videos and no provider data from Explore. A saved item keeps only its platform, ID and a clean link.
