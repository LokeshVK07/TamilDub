from dataclasses import dataclass


@dataclass
class AppError(Exception):
    code: str
    message: str
    status: int = 400
    retryable: bool = False


class LeaseLost(Exception):
    pass


class Cancelled(Exception):
    pass
