"""Domain errors, mapped to HTTP responses in one place."""


class VoiceGuardError(Exception):
    status_code = 400
    code = "bad_request"


class ConflictError(VoiceGuardError):
    status_code = 409
    code = "conflict"


class NotFoundError(VoiceGuardError):
    status_code = 404
    code = "not_found"


class PayloadTooLargeError(VoiceGuardError):
    status_code = 413
    code = "payload_too_large"


class UploadParseError(VoiceGuardError):
    status_code = 422
    code = "unparseable_upload"
