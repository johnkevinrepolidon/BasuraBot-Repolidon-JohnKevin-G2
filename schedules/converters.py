class SafeIdConverter:
    """Matches 1 to 18 digits, so absurdly long numbers give a clean 404."""

    regex = "[0-9]{1,18}"

    def to_python(self, value):
        return int(value)

    def to_url(self, value):
        return str(value)