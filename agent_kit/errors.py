"""Error types for the model adapter.

These describe local configuration, transport, and response-shape failures.
They are never circuit verdicts: never convert them into "pass" or an answer.
"""


class FeatureNotImplemented(NotImplementedError):
    """An implementation milestone is missing, not a circuit verdict."""


class ConfigError(ValueError):
    """Local configuration is missing or invalid (env vars in .env)."""


class ModelServiceError(Exception):
    """The model API call failed at the HTTP/transport level.

    Attributes:
        status_code: last HTTP status received, or None when no HTTP
            response was received (connection error / timeout).
        retryable: True when the failure was a retryable condition
            (connection error, timeout, 429/500/502/503/504), even if
            retries are now exhausted. False for 4xx rejections.
        record: sanitized log record attached by agent_kit.client.
    """

    def __init__(self, message, *, status_code=None, retryable=False):
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable
        self.record = None


class ModelResponseError(Exception):
    """The model API returned an unusable response.

    Covers malformed JSON, a missing output field, an incomplete/failed
    response status, and tool-call arguments that are not valid JSON.
    Attribute `record` holds the sanitized log record from agent_kit.client.
    """

    def __init__(self, message):
        super().__init__(message)
        self.record = None
