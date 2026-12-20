"""Fixed report text. Legal wording lives in code, not in a prompt the model can paraphrase."""

DISCLAIMER = (
    "Lotwise provides general information only. It is not legal, planning, engineering "
    "or financial advice. Every result must be reviewed by a qualified professional and "
    "confirmed with the City of Hamilton before you design, finance or build."
)


def get_disclaimer() -> dict:
    """Return the mandatory disclaimer that must appear verbatim in every report."""
    return {"disclaimer": DISCLAIMER}
