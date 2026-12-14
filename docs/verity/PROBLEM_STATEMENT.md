# Problem Statement: Verity

**Track:** 3, Inclusive and Multilingual Electoral/Civic Technology
**Problem statement:** 3A, voter-information assistant (answers only from approved, cited sources, in English, Pidgin, Hausa, Yoruba and Igbo, by text and voice)
**Team:** Verity (Fakorode Henry, Muiz Adeyemi, Yusuf Abdulwahab)

## Who

Nigerian voters who have a practical question about how to take part in an election, or who
have seen a claim about the election and want to know whether it's true. They want to know
how to register, how to collect or replace a PVC, where and when to vote, what help exists
for voters with disabilities, and how to report problems. In particular:

- voters who are more comfortable in Nigerian Pidgin or a Nigerian language than in formal English;
- voters with low literacy or a visual impairment, for whom speaking and listening is easier than reading;
- voters with a basic feature phone and little or no data, who can make a call but not browse.

## The pain

Official answers exist, in INEC publications and the Electoral Act, but they are long,
written in formal English, and spread across documents and web pages. When people
can't find a clear answer quickly, they ask friends or forward messages on WhatsApp.
Wrong information spreads the same way: a viral message about a changed date, a
required document or a "new rule" can stop someone from voting.

General-purpose chatbots don't solve this. They can produce fluent, confident answers
that are not in any official source, which is exactly the harm this track's brief warns
about ("no invented electoral rules or dates").

## The evidence

### Misinformation in past elections

- **2023 general election.** Nigerian fact-checkers said "Photos, videos and text messages
  were doctored and shared massively on WhatsApp, and this became a conduit for false
  narratives and fake news." Twelve organisations formed a coalition to keep up. A fact-checking
  editor said politicians "craft falsehoods and then pay some of their supporters to spread
  them on social media." (Patrick Egwu, Reuters Institute, 12 September 2023.)
- **28 February 2023.** A widely shared post said the presidential winner had already been
  declared. Dubawa rated it incorrect: INEC had not yet announced a winner.
- **8 March 2023.** A claim treated early uploads on INEC's results portal as final and said
  they showed one candidate winning 19 states. Dubawa rated it misleading: 12,613 of 176,846
  polling units' results had not yet been uploaded.
- **2026, ahead of the 2027 elections.** INEC has had to answer a stream of rumours: a
  "released" election timetable, a "reopened" voter registration with a fake link, AI-generated
  photos "in" the voters register (INEC statement of 27 October 2026), and a claim that INEC
  "would log everybody out in BVAS" (5,653 reposts and 44,600 likes when Fact Check Africa
  checked it in November 2026).
- **Where people get news.** 52.1% of people in an SBM Intelligence survey (829 respondents,
  July 2026) named social media, dominated by WhatsApp, as their main news source, and 66.5%
  were extremely or very concerned about AI-made political misinformation. 53% of online news
  users in Nigeria get news on WhatsApp (Reuters Institute Digital News Report 2025).

### When voters can't get information

- **Turnout has fallen sharply.** Presidential turnout was 69% in 2003, 53.7% in 2011,
  43.7% in 2015, 34.75% in 2019 and 26.72% in 2023 (24.9 million of 93.47 million registered
  voters). Inadequate voter education is named among the causes, alongside lost trust,
  insecurity and logistics. (Olusegun Adeniyi, June 12 lecture, reported by Leadership,
  12 June 2026.) We don't claim that missing information alone caused the fall.
- **Voter cards not collected.** Days before the 2023 election, INEC said 87,209,007 PVCs had
  been collected and 6,259,229 (6.7%) had not. Without a PVC, a registered voter can't vote.
  (Techeconomy, 23 February 2023, reporting INEC's briefing.)
- **Polling units hard to find.** After polling units rose from 119,973 to 176,846, INEC said
  in February 2023 that after the BVAS mock accreditation "some voters could not easily
  identify their polling units". (Leadership, 13 February 2023.)
- **Who is hardest to reach.** About 23 million voters on the 2023 register were aged 50 or
  over (INEC figures via Leadership, January 2023). Adult literacy was 70.4% in 2024 (World
  Bank), so about 3 in 10 adults can't read and write. About 130 million Nigerians (54.5%)
  weren't online at the end of 2025 (DataReportal, Digital 2026: Nigeria).

### Sources

- Reuters Institute, "We can't do this alone": https://reutersinstitute.politics.ox.ac.uk/news/we-cant-do-alone-nigerian-fact-checkers-teamed-debunk-politicians-false-claims-years-election
- Dubawa, winner not yet announced (28 February 2023): https://dubawa.org/false-inec-yet-to-announce-winner-of-nigerias-2023-presidential-election/
- Dubawa, results portal claim (8 March 2023): https://dubawa.org/?s=IReV+19+states
- Leadership, "The Silence At The Polls Is Growing Louder" (12 June 2026): https://leadership.ng/june-12-the-silence-at-the-polls-is-growing-louder-olusegun-adeniyi-raises-the-alarm-over-voter-apathy/
- Techeconomy, "INEC says 87m PVCs collected; 6m uncollected" (23 February 2023): https://techeconomy.ng/2023-elections-inec-says-87m-pvcs-collected-6m-uncollected/
- Leadership, "Why Elections Will Not Hold In 240 Polling Units – INEC" (13 February 2023): https://leadership.ng/why-elections-will-not-hold-in-240-polling-units-inec/
- INEC statement on AI photographs in the preliminary register (27 October 2026): https://inecnigeria.org/press/clarification-on-alleged-ai-generated-photographs-in-the-preliminary-register-of
- SBM Intelligence (July 2026), Fact Check Africa (November 2026), Reuters Institute Digital News Report 2025, World Bank, DataReportal: as cited in the pitch deck.

All pages were read on 12 or 13 December 2026. Some publishers' pages could not be opened
from our build environment, so figures we couldn't confirm on a page we read (for example
post-election surveys of why people didn't vote) are left out.

## What Verity does about it

Verity does two things, on the channels voters already use (WhatsApp, Instagram, a phone
call and the web), by text or voice, in English, Pidgin and Yoruba:

1. **Answers questions about voting.** Every answer is a short, pre-written **answer card**,
   taken from the Electoral Act 2026 or INEC's 2026 Regulations and Guidelines, checked by a
   person, and quoted with its source.
2. **Checks what voters see.** A forwarded message, a screenshot or a comment is matched
   against statements INEC has published and checks by IFCN-verified fact-checkers. Verity
   quotes what INEC or the fact-checker said, with the date and a link. It never gives a
   verdict of its own.

Verity's software only matches the message to the best card. If no card matches well enough,
it says it can't confirm and points to the official INEC route. It refuses partisan
questions. No language model writes answers at any point, so Verity can't invent a rule.

## What success looks like

- Zero unsupported answers: every reply is a reviewed card or a fixed refusal.
- Correct card for most real questions, measured per language on a held-out test set.
- Off-topic and partisan questions refused.
- Usable by voice on any phone, and in Pidgin, with native-speaker sign-off.

**This prototype is not approved for operational electoral deployment.**
