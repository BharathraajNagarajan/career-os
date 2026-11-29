from app.opportunities.normalize import collapse_whitespace

UNTITLED = "Untitled opportunity"


def one_line(value: str) -> str:
    return collapse_whitespace(value)


def company_and_title(company: str | None, title: str | None) -> str:
    parts = [one_line(part) for part in (company, title) if part and one_line(part)]
    return " · ".join(parts) if parts else UNTITLED
