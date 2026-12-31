class FinanceError(Exception):
    status = 400


class ValidationError(FinanceError):
    status = 422


class NotFoundError(FinanceError):
    status = 404


class ConflictError(FinanceError):
    status = 409
