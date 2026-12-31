# Eye View free desk

God's Eye View, run by GitHub alone. No Claude plan, no paid data, no server.

## What it does, in plain words

Every weeknight, after the existing "Eye View nightly backbone" job pulls the official closes:

1. **Grades** yesterday's three calls on the official Cboe closes.
2. **Settles the paper book** (pretend $10,000, never advice): it holds the S&P all day and places $100 paper bets on the range and the fear-gauge band at their own odds.
3. **Writes tomorrow's three calls** with the desk's own rules: S&P up at 54% (the base rate), an 80% S&P range, an 80% VIX band. A replay of December's calls gives the same ranges as the Claude desk.
4. **Rebuilds the website**: God's Eye View, the new "Calls and scores" page, the Deck and the Orchard.

Every weekday morning it writes the **Market Weather** story. With a free Google Gemini key it explains why the market moved and what's on today's calendar, with sources. Without a key it shows the numbers only.

Every Sunday morning, with the key, it writes the week's **Market Orchard**.

## Turning it on (all on github.com, no terminal)

1. **Merge** the pull request that adds this folder (the green "Merge" button).
2. **Turn on the website**: repository **Settings > Pages**, under "Build and deployment", set **Source** to **GitHub Actions**.
3. **Optional, for the written story:** get a free key at Google AI Studio (aistudio.google.com, "Get API key"). Then in this repository go to **Settings > Secrets and variables > Actions > New repository secret**, name it `GEMINI_API_KEY` and paste the key. Never paste it anywhere else.
4. **First run now** (optional): **Actions > Eye View free desk > Run workflow**.

The site will be at `https://urstrulykalpesh098.github.io/test/`. Anyone with the link can open it; it holds market data only.

## What it doesn't do

The options paper book (it never traded), the event previews, the money-flow and credit write-ups, the HQ and Desk Room pages, the CFA weekly card, "Ask the desk" and the Muse email bridge stay with the Claude desk. The nightly backbone keeps updating the flows, credit and bench data in this repository.

## Where things live

- Code: `freedesk/` on `main`. Workflow: `.github/workflows/freedesk.yml`.
- Results: `analyses/output/freedesk/` on the desk branch (`claude/miro-fish-7vjyrd`): `state.json` (book, open calls, graded ledger), `calls.json`, `scoreboard.json`, `trades.json`, `story.json`, `orchard.json`, `today.json`.
- Seed: `freedesk/seed/` holds the Claude desk's state at the 30 Dec 2026 close, so the record continues.
- Check it offline: `python -m unittest discover -s freedesk/tests`.

Not investment advice. Paper trades only.
