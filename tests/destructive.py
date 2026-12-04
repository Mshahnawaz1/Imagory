"""Answer ``confirm_destructive`` in UI tests, whose real box would block."""


def answer_destructive(monkeypatch, module, confirmed: bool = True) -> list[tuple[str, str]]:
    """Make ``module``'s destructive confirmations answer ``confirmed``; return the list that
    collects each one's title and text."""
    asked: list[tuple[str, str]] = []

    def answer(_parent, title, text, _action):
        asked.append((title, text))
        return confirmed

    monkeypatch.setattr(module, "confirm_destructive", answer)
    return asked
