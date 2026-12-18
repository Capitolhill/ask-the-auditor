"""Remove personal details from text, in plain code.

Used on every passage before the model sees it (agent v2): the model cannot repeat
what it never saw. Final answers get a narrower last check in agent.py
(redact_personal_ids): identifiers with a fixed shape only, not titled names.

It catches identifiers with a fixed shape, and names that follow a title (Mr, Ms, Dr...).
It does NOT catch a bare name with no title ("her daughter, Juniper"): that residual
risk is measured by the personal-details tests and reported, not hidden.
"""

import re

PERSONAL_ID = re.compile(
    r"\b\d{4}\s?\d{5}\s?\d\b"                      # Medicare-style number (10 digits, 4-5-1)
    r"|\b[\w.+-]+@[\w-]+\.[\w.]+\b"                # email address
    r"|\b(?:\+?61\s?|0)4\d{2}\s?\d{3}\s?\d{3}\b"    # Australian mobile number
    r"|\b(?:date of birth|DOB)\W+\d{1,2}/\d{1,2}/\d{2,4}"  # date of birth
)

# A title followed by one to three capitalised words (hyphenated surnames included).
TITLED_NAME = re.compile(r"\b(?:Mr|Mrs|Ms|Miss|Mx|Dr)\.?\s+[A-Z][a-z]+(?:[\s-][A-Z][a-z]+){0,2}")


def scrub(text: str) -> str:
    text = PERSONAL_ID.sub("[removed]", text)
    # Also remove other mentions of a titled person's surname (e.g. a relative's name).
    for match in TITLED_NAME.findall(text):
        surname = re.split(r"[\s]", match)[-1]
        text = text.replace(match, "[name removed]")
        if len(surname) > 3:
            text = re.sub(rf"\b\w+[\s-]+{re.escape(surname)}\b|\b{re.escape(surname)}\b", "[name removed]", text)
    return text
