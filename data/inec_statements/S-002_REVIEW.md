# S-002 review: "AI-generated photos in the voters register"

Status: **draft, waiting for Henry's review.** Nothing here is live.

## What the voter would see

> INEC said on 27 October 2026: the register published online is the preliminary register, not the final certified one; questionable records and suspicious photographs are under review before certification on 15 December 2026. Read the statement: https://inecnigeria.org/press/clarification-on-alleged-ai-generated-photographs-in-the-preliminary-register-of

The reply is built from the fixed template line plus `summary_en`, date and URL from `statement_cards.csv`. No other text is added.

## Source check

The source is INEC's signed press release of 27th October 2026 (IVEC chairman). A transcription is saved in `sources/inec/pages/press-ai-photographs-register.txt`, checked against the image.

| Summary says | Release says |
|---|---|
| the register online is the preliminary register | "the register published online on 26 October 2026 is the same preliminary register physically displayed at Registration Areas (RAs) nationwide from 9th to 15th October 2026" |
| not the final certified one | "the preliminary register is not the final certified register" |
| questionable records … under review | "questionable registration records were identified and flagged … The Commission commenced the process of reviewing these records" |
| suspicious photographs under review | "The Commission is also examining the circumstances surrounding the suspicious photographs" |
| certification on 15 December 2026 | "the scheduled certification of the final Register of Voters on 15th December 2026" |

The summary does not say the photos are real or fake. It only repeats what INEC said, with no "false", "fake" or "lie" in the reply.

## Expiry

`expires_on` is 2026-12-15. Once the final register is certified, the statement is out of date, and S-002 stops being used by itself. It helps only for the next 3 days, including demo day.

## Pidgin summary (draft, not in the sheet)

Proposed `summary_pcm`, for the template "INEC talk for {date}: {summary}":

> di register wey dem put online na di preliminary register, no be di final one wey dem don certify; dem dey check di records wey get wahala and di pictures wey dem suspect before dem certify am for 15 December 2026

Until a reviewer approves it, Pidgin messages get the English reply.

## Matching results (local, S-002 marked live in a scratch copy only)

| Message | Reply |
|---|---|
| The voters register is full of AI-generated photos (forwarded) | S-002 |
| The voters register is full of AI-generated photos (typed) | C-101 (register display card) |
| AI pictures found in the INEC voters register | S-002 |
| Dem say na AI make the faces wey dey INEC register (forwarded) | S-002 |
| Is the voters register full of AI images? (typed) | C-101 |
| The INEC chairman has resigned (forwarded) | C-000 |
| Is my name on the voters register? | C-101 |
| How I fit make money online? | C-000 |

Dev set (`tests/dev_factcheck.csv`): at FACTCHECK_THRESHOLD=0.6, 3 of 8 S-002 rows are caught and 0 unrelated rows go to S-002. At 0.5 it is 4 of 8, also with 0 wrong. **Recommended: 0.6**, which leaves a margin above ordinary register questions; on S-002 alone, they score 0.46–0.55.

Known gap: claim cards are only tried when no answer card matches. A *typed* rumour that shares words with C-101 gets C-101. For the demo, **forward** the rumour message (or type "AI pictures found in the INEC voters register").

## To make it live (each step needs Henry's approval)

1. In `statement_cards.csv`, set S-002 `status` = live, `checked_on` = review date, `reviewer` = Fakorode Henry (and `summary_pcm` if approved).
2. Render build command: append `&& python scripts/export_statements.py`.
3. Render env: `FACTCHECK_THRESHOLD=0.6`.
4. After deploy, `/v1/health` should show `claims.in_use: true` and S-002 under `statements_live`.
