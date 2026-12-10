# Sources

Every answer card cites one of the official documents listed here. Download the
document, add a row, and cite it in the card's `source_title` and `source_section`.

Use the **Electoral Act 2026** (not the 2022 Act) for any rule the Act covers.
Never call or scrape live INEC systems (voter verification, polling unit
locator, IReV); only download published documents.

| File | Title | URL | Downloaded | By |
| --- | --- | --- | --- | --- |
| `inec/Electoral-Act-2026.pdf` | Electoral Act, 2026 (repeals the 2022 Act; 124 pages, searchable text) | https://inecnigeria.org/documents/Electoral-Act-2026.pdf | 2026-12-09 | Henry |
| `inec/Electoral-Act-2026.txt` | Body text of the Act PDF, margin headings removed, pages separated by form feeds (made by `scripts/extract_act_text.py`; used by `scripts/check_card_evidence.py`) | (from the PDF above) | 2026-12-10 | Henry |
| `inec/REGULATIONS-AND-GUIDELINES-FOR-2026.pdf` | Regulations and Guidelines for the Conduct of Elections, 2026 (41 pages, scanned; searchable text in `inec/REGULATIONS-AND-GUIDELINES-FOR-2026.ocr.txt`) | https://inecnigeria.org/documents/guidelines/REGULATIONS-AND-GUIDELINES-FOR-2026.pdf | 2026-12-09 | Henry |
| `inec/2023-Election-Procedure.pdf` | 2023 General Election Voting Procedures (8 pages; also published, byte-identical, at https://inecnigeria.org/documents/guidelines/2023-Election-Procedure-1.pdf; linked from INEC's Voter Education page as the 2023-2027 procedure manual; check each point against the 2026 Act and Regulations) | https://inecnigeria.org/documents/voter-education/2023-Election-Procedure.pdf | 2026-12-09 | Henry |
| `inec/FRAMEWORK-FOR-IDP-VOTING-.pdf` | Framework for Voting by Internally Displaced Persons, December 2018 (check against the 2026 Act) | https://inecnigeria.org/documents/resources/downloads/FRAMEWORK-FOR-IDP-VOTING-.pdf | 2026-12-09 | Henry |
| `inec/Electronic_Transmission___Collation_Of_Result-5.pdf` | Electronic Transmission and Collation of Results (4 pages; written under the 2022 Act, so check against the 2026 Act) | https://inecnigeria.org/documents/guidelines/Electronic_Transmission___Collation_Of_Result-5.pdf | 2026-12-09 | Henry |
| `inec/Regulations-and-Guidelines-2026_UPDATED.pdf` | Regulations and Guidelines for Political Parties, 2026 (34 pages; party registration, primaries, conduct) | https://inecnigeria.org/documents/parties/Regulations-and-Guidelines-2026_UPDATED.pdf | 2026-12-09 | Henry |
| `inec/Regulations-and-Guidelines-2026_UPDATED.txt` | Text of the party Regulations PDF (`pdftotext`), pages separated by form feeds; used by `scripts/check_card_evidence.py` | (from the PDF above) | 2026-12-10 | Henry |
| `inec/ContinuousVoterRegistrationGuide.pdf` | Continuous Voter Registration Guide (105 pages; written under the Electoral Act 2006, so check against the 2026 Act) | https://inecnigeria.org/documents/resources/articles/ContinuousVoterRegistrationGuide.pdf | 2026-12-09 | Henry |
| `inec/INEC-guidelines-for-registration-of-voters.pdf` | Guidelines for Registration of Voters, 2006 (24 pages; check against the 2026 Act) | https://inecnigeria.org/documents/resources/articles/INEC-guidelines-for-registration-of-voters.pdf | 2026-12-09 | Henry |
| `inec/ELECTORAL-OFFENCES-AND-PENALTIES-latest-FEBRUARY-2019.pdf` | Electoral Offences and Penalties, February 2019 (9 pages; cites the 2010 Act: offences and penalties must be taken from the 2026 Act) | https://inecnigeria.org/documents/voter-education/ELECTORAL-OFFENCES-AND-PENALTIES-latest-FEBRUARY-2019.pdf | 2026-12-09 | Henry |
| `inec/CONDUCT-OF-SUPPLEMENTARY-ELECTIONS.pdf` | Press release: Conduct of Supplementary Elections, 27 March 2023 (1 page, scanned; historical: dates and places refer to 2023) | https://inecnigeria.org/documents/CONDUCT-OF-SUPPLEMENTARY-ELECTIONS.pdf | 2026-12-09 | Henry |
| `inec/Policy-on-Election-Technology-PETAD-2025.pdf` | Policy on Election Technology Acquisition and Deployment (PETAD), policy 01/2025, effective 25 September 2025 (10 pages) | https://inecnigeria.org/documents/uploads/2026/10/4e7c4c90-4ebd-4d7f-ab61-0f1f8980a28a-policy-on-election-technology-acquisition-and-deployment-pet.pdf | 2026-12-09 | Henry |
| `inec/Policy-on-Election-Technology-PETAD-2025.txt` | Text of the PETAD PDF (`pdftotext`), pages separated by form feeds; used by `scripts/check_card_evidence.py` | (from the PDF above) | 2026-12-10 | Henry |
| `inec/Regulations-for-IDP-Voting-2018.pdf` | Regulations for Voting by Internally Displaced Persons, December 2018 (4 pages; check against the 2026 Act) | https://inecnigeria.org/documents/resources/downloads/REGULATIONS.pdf | 2026-12-09 | Henry |
| `inec/REGULATIONS-AND-GUIDELINES-FOR-THE-CONDUCT-OF-ELECTIONS-2022_updtd.pdf` | Regulations and Guidelines for the Conduct of Elections, 2022 (37 pages; replaced by the 2026 Regulations) | https://inecnigeria.org/documents/resources/downloads/REGULATIONS-AND-GUIDELINES-FOR-THE-CONDUCT-OF-ELECTIONS-2022_updtd.pdf | 2026-12-09 | Henry |
| `inec/Regulations-and-Guidelines-2019.pdf` | Regulations and Guidelines for the Conduct of Elections, 2019 (33 pages; replaced by the 2026 Regulations) | https://inecnigeria.org/documents/resources/downloads/Regulations-and-Guidelines-2019.pdf | 2026-12-09 | Henry |
| `inec/PVC-Collection-centers-for-Ward-level-1.pdf` | List of PVC Collection Centres for Ward Level Collection, 6-15 January 2023 (312 pages; historical: places and dates refer to 2023) | https://inecnigeria.org/documents/resources/rac/PVC-Collection-centers-for-Ward-level-1.pdf | 2026-12-09 | Henry |
| `inec/Pocketbook-for-Political-Party-Agents.pdf` | Pocketbook for Political Party Agents, 2007 General Elections (34 pages; historical) | https://inecnigeria.org/documents/resources/articles/Pocketbook-for-Political-Party-Agents.pdf | 2026-12-09 | Henry |
| `inec/INEC-GENDER-POLICY-2021-2025.pdf` | INEC Gender Policy 2021-2025 (29 pages) | https://inecnigeria.org/documents/voter-education/INEC-GENDER-POLICY-2021-2025.pdf | 2026-12-09 | Henry |
| `inec/Independent-National-Electoral-Commission-Gender-Policy.pdf` | INEC Gender Policy, earlier edition (28 pages; replaced by the 2021-2025 edition) | https://inecnigeria.org/documents/resources/downloads/Independent-National-Electoral-Commission-Gender-Policy.pdf | 2026-12-09 | Henry |
| `inec/PDF.Revised-INEC-Communication-Policy.pdf` | INEC Communication Policy, revised edition, August 2019 (56 pages) | https://inecnigeria.org/documents/resources/downloads/PDF.Revised-INEC-Communication-Policy.pdf | 2026-12-09 | Henry |
| `inec/COMMUNICATION-POLICY-NEW.pdf` | Communication Policy/Strategy for INEC (9 pages, undated) | https://inecnigeria.org/documents/resources/downloads/COMMUNICATION-POLICY-NEW.pdf | 2026-12-09 | Henry |

Prefer the **Electoral Act 2026** and the **Regulations and Guidelines 2026**; the
older documents above may be superseded on some points, so a card citing one must
match the 2026 texts. URLs with spaces or odd characters were copied exactly from
INEC's site. The 2026 Regulations PDF is a scan. `REGULATIONS-AND-GUIDELINES-FOR-2026.ocr.txt` is
machine-read text of it (Tesseract OCR, page markers included) for searching only:
OCR can misread words and numbers, so always confirm a clause against the PDF page
before a card quotes it.

Several documents predate the 2026 Act (marked above). They are kept so the team
knows the full picture, but where they and the 2026 Act or Regulations differ, the
2026 text wins, and a card must not state a rule, date or penalty that only an
older document gives. Candidate lists are never used: cards name no candidates or
parties.

Not available: INEC's "Guidelines for Election Observation" is linked on its site
(resources/articles/INEC-guidelines-for-election-observation.pdf) but returned
404 Not Found on 2026-12-09.
