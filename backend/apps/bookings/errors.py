class BookingError(Exception):
    def __init__(self, code, message, status, **details):
        super().__init__(message)
        self.status = status
        self.data = {"code": code, "message": message, **details}


def session_required():
    return BookingError("SESSION_REQUIRED", "Initialisez votre session de réservation.", 403)


def hold_not_found():
    return BookingError("NOT_FOUND", "Ce blocage est introuvable.", 404)


def hold_expired():
    return BookingError("HOLD_EXPIRED", "Ce blocage a expiré.", 410)
