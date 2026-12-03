class Pending:
    """A request the service cannot yet confirm; the caller may retry it unchanged."""

    def __init__(self, document):
        self.document = document
