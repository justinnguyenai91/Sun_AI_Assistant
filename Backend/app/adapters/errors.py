class MesAuthError(Exception):
    """MES rejected our credentials (401/601 unauthorized_invalid_token)."""

    def __init__(self, endpoint: str, detail: str = ""):
        self.endpoint = endpoint
        self.detail = detail or "unauthorized"
        super().__init__(f"{endpoint}: {self.detail}")
