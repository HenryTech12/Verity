# Next cards to approve: C-122, C-115, C-116

Drafted 11 December 2026. **Drafts, not answers yet**: nothing here is shown to voters until a
reviewer approves it in `data/cards/cards.csv` (`status` = `live`, `checked_on`, `reviewer`).
Approve each language separately; a native speaker signs the Pidgin and Yoruba rows.

Why these three: "Can I vote at 17?" currently gets the polling-unit card (C-107), because no
live card covers the voting age. With C-122 live it scores 1.0 on C-122. C-115 and C-116 have
had no answer; their answers only repeat INEC's contact details, word for word as in the
reviewed C-000.

## C-122: What is the minimum age to vote?

Source: Electoral Act, 2026, s.12(1)(b): "has attained the age of 18 years;" (in `evidence.csv`).

| Lang | Answer | In the sheet? |
|---|---|---|
| en | You must be at least 18 years old to register as a voter. | Yes (drafted earlier) |
| pcm | You must don reach at least 18 years before you fit register as voter. | **No.** Paste it into the `answer` column when you approve it: the sheet keeps Pidgin answers of Act-based cards empty until a Pidgin speaker signs them (`tests/test_card_evidence.py`). |
| yo | Ẹ gbọ́dọ̀ ti pé ọmọ ọdún méjìdínlógún (18) ó kéré tán kí ẹ tó lè forúkọsílẹ̀ gẹ́gẹ́ bí olùdìbò. | Yes |

New wordings: en "How old must I be to vote?"; a Yoruba question and 4 paraphrases.

## C-116: Where can I find official election information?

Source: INEC contact page, https://inecnigeria.org/contact (the same details as C-000).

| Lang | Answer |
|---|---|
| en | INEC is the official source of election information. Call 0700-CALL-INEC (0700-2255-4632), email iccc@inec.gov.ng, or visit inecnigeria.org. |
| pcm | INEC na di official place for election information. Call 0700-CALL-INEC (0700-2255-4632), email iccc@inec.gov.ng, or visit inecnigeria.org. |
| yo | INEC ni orísun ìròyìn ìdìbò tó péye. Ẹ pe 0700-CALL-INEC (0700-2255-4632), ẹ kọ ímeèlì sí iccc@inec.gov.ng, tàbí ẹ lọ sí inecnigeria.org. |

## C-115: How can I tell if a viral election message is fake?

Source: INEC contact page, https://inecnigeria.org/contact. The answer only says where to check;
it gives no verdict and doesn't use the words "false", "fake" or "lie".

| Lang | Answer |
|---|---|
| en | Before you share it, check it with INEC's own channels: visit inecnigeria.org, call 0700-CALL-INEC (0700-2255-4632) or email iccc@inec.gov.ng. |
| pcm | Before you share am, check am with INEC own channels: visit inecnigeria.org, call 0700-CALL-INEC (0700-2255-4632) or email iccc@inec.gov.ng. |
| yo | Kí ẹ tó pín in, ẹ ṣàyẹ̀wò rẹ̀ lọ́dọ̀ INEC: ẹ lọ sí inecnigeria.org, ẹ pe 0700-CALL-INEC (0700-2255-4632) tàbí ẹ kọ ímeèlì sí iccc@inec.gov.ng. |

## Still no answer

C-103 (collecting a PVC) and C-113 (reporting vote buying or intimidation): the 2026 Act and
Regulations don't describe either, so they stay empty and get C-000 until someone finds an
official source.
