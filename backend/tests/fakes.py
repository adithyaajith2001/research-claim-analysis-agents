import json
from types import SimpleNamespace


class FakeGemini:
    """Stands in for google.genai.Client; returns the queued answers in order."""

    def __init__(self, *answers):
        self.answers = [a if isinstance(a, str) else json.dumps(a) for a in answers]
        self.prompts = []
        self.models = self

    def generate_content(self, model, contents, config):
        self.prompts.append(contents)
        return SimpleNamespace(text=self.answers.pop(0))
