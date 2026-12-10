"""Remove personal details from a message before it leaves our server (the Groq router).

The router's labels (kind, area, language) never need an email address, a phone number or a
voter's ID, so these are replaced with placeholders before the call. Hackathon rule 3 prefers
anonymised data, and this keeps personal data away from Groq.

- email addresses → [EMAIL]
- long letter-and-digit codes, such as a Voter Identification Number (VIN) → [ID]
- phone numbers and any other run of 7 or more digits (spaces, dashes, dots and brackets
  between the digits allowed, an optional leading +) → [NUMBER]

Short numbers (a year, a date, "18 years") are kept: they matter to the question and identify
nobody. "0700-CALL-INEC" is kept too: it has only 4 digits.
"""

import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.UNICODE)
# A token of 8 or more letters and digits that has both (a VIN is 19 characters, e.g. 90F5B0A3C9295412345).
CODE = re.compile(r"\b(?=[A-Za-z0-9]*[A-Za-z])(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{8,}\b")
# 7 or more digits, with at most 2 separator characters between any two digits.
NUMBER = re.compile(r"\+?\(?\d(?:[\s\-.()]{0,2}\d){6,}\)?")


def redact(text: str) -> str:
    """`text` with emails, ID-like codes and long numbers replaced by placeholders."""
    text = EMAIL.sub("[EMAIL]", text)
    text = CODE.sub("[ID]", text)
    return NUMBER.sub("[NUMBER]", text)
