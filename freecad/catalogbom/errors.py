"""Structured user-facing errors that remain compatible with ValueError handling."""


class CatalogBOMError(ValueError):
    """Keep the source template and parameters available for GUI translation."""

    def __init__(self, sourceText, **formatValues):
        self.sourceText = sourceText
        self.formatValues = formatValues
        super().__init__(sourceText.format(**formatValues))

    def translated(self, translate):
        return translate(self.sourceText).format(**self.formatValues)
