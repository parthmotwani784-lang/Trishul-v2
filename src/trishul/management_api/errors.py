class Denied(Exception):
    """Fixed public error; never constructed from a domain exception."""

    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
