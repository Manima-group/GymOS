import string


class ProviderNotConfigured(RuntimeError):
    """Credentials/templates missing: the message is skipped (not failed, not charged)."""


class ProviderError(RuntimeError):
    """The provider rejected the request."""


def template_vars(template: str) -> list[str]:
    """Placeholder names of a Gym-OS template in order of appearance, without duplicates.
    {brand} (the gym's name for a white-label gym) is left out: SMS (DLT) and WhatsApp templates are approved with
    fixed wording, so register the login/reset templates without a brand name (see docs/WHITE_LABEL.md)."""
    from app.modules.notify import TEMPLATES

    seen: list[str] = []
    for _, field, _, _ in string.Formatter().parse(TEMPLATES.get(template, "")):
        if field and field != "brand" and field not in seen:
            seen.append(field)
    return seen
