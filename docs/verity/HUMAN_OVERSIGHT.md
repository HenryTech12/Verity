# Human Oversight: Verity

How Verity meets section 7.6 of the AI4Elections concept document: who reviews outputs,
manages errors, responds to complaints and addresses harms.

## In short

People decide what Verity says. The software only decides which checked answer fits a
voter's message, or that none fits.

- **Every answer a voter sees was written and checked by a named team member** before it went
  live. No AI writes or changes an answer.
- **Verity never makes a finding of its own.** For a rumour, it quotes what INEC (or a named,
  IFCN-verified fact-checker) said, with the date and a link. If nobody has addressed it,
  Verity says "We can't confirm that" and gives INEC's contacts.
- **When unsure, Verity refuses rather than guesses.** A match below a threshold set from test
  data gets the "can't confirm" reply.
- **Anyone can reach a person.** Typing "help", "human" or "complain" gets the team's contact
  and INEC's official contacts.

## Who does what

| Role | Responsible for | Who |
| --- | --- | --- |
| Answer reviewer | Checks each answer against the Electoral Act 2026 or INEC's 2026 Regulations and Guidelines before it goes live, in English, Pidgin and Yoruba. Their name is recorded on the answer. | Abdulwahab Yusuf (54 of the 63 live answers, and the Pidgin and Yoruba system lines) and Fakorode Henry (9) |
| Statement and fact-check reviewer | Writes each rumour card from INEC's own statement or a fact-checker's page, sets its expiry date, and retires it when it goes out of date | Fakorode Henry |
| Accuracy owner | Sets the confidence threshold below which Verity refuses, and runs the evaluation before changes go live | Muiz Adeyemi |
| Service owner | Runs the live service, handles complaints and errors, and pulls an answer if it's wrong | Fakorode Henry |

The live answers are 20 voter questions plus the "can't confirm" reply, each in three
languages. 294 more answers are drafted and wait for a reviewer. Drafts are never shown to
voters (`INCLUDE_DRAFTS=false`).

## How an answer goes live

1. **Draft.** A team member writes the answer from a public source: the Electoral Act 2026,
   INEC's 2026 Regulations and Guidelines, or an INEC statement. AI may help draft wording for
   the team to edit, but a draft is never shown to voters.
2. **Check.** A reviewer reads the source, checks every fact in the answer, and records their
   name and the date. Only then is the answer marked live.
3. **Show the source.** Every reply carries its source and link.
4. **Expire.** Rumour answers have an end date (`expires_on`) and stop being used after it.
   `/v1/health` lists answers that expire within 14 days.
5. **Re-check.** Before an election, and daily during one, the reviewers re-read live rumour
   answers against INEC's latest statements.

## When Verity is wrong

**How problems reach us**

- **From voters:** "help", "human", "complain" or "abeg I wan talk to person" gets the team's
  support email and INEC's contacts (0700-CALL-INEC, iccc@inec.gov.ng). This reply is fixed
  and never goes through matching.
- **From monitoring:** the request log records which answer was given, the match score,
  whether it refused, and errors. It never records message text, phone numbers or account
  names, so patterns can be spotted without holding personal data.
- **From INEC or a fact-checker:** a new statement or a correction to an old one.

**What we do**

1. The service owner checks the complaint against the answer's source.
2. If the answer is wrong or out of date, they mark it as a draft. The live service picks up
   the change on its next deploy, usually within a few minutes, and voters get the "can't
   confirm" reply for that question instead.
3. A reviewer corrects the answer, and it goes back live only after a fresh check.
4. If an answer could have misled voters about how, when or where to vote, we tell the
   organisers and record what happened.

Verity answers the same way for everyone and never decides anything about a person: no
profiles, targeting or persuasion.

## Limits

- Only 20 voter questions have checked answers so far.
- A rumour gets a real answer only if INEC or a fact-checker has already addressed it.
- Hausa and Igbo aren't supported yet, and the phone line speaks English and Pidgin only.
- The Pidgin and Yoruba answers were checked by one team member and still need review by
  native speakers and by INEC.
- The optional AI labeller (`ROUTER=groq`) is off on the live service. When on, message text
  goes to Groq to be sorted into fixed labels, with phone numbers, emails and ID numbers
  removed first; it can only steer a message to a checked answer or the "can't confirm" reply.

See [SAFETY_AND_LIMITATIONS.md](SAFETY_AND_LIMITATIONS.md) for the full risk register and the
conditions for further testing.
