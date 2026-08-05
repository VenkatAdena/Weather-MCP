"""Error Recovery Module

Provides enhanced error handling, distinguishing recoverable vs. fatal failures,
and intelligent resume decisions for weather fetch operations.
"""

import asyncio
import logging
import random
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)


class ErrorType(Enum):
    """Classification of error types."""

    NETWORK_ERROR = "network_error"
    TIMEOUT_ERROR = "timeout_error"
    API_ERROR = "api_error"
    RATE_LIMIT_ERROR = "rate_limit_error"
    INVALID_INPUT_ERROR = "invalid_input_error"
    SESSION_EXPIRED_ERROR = "session_expired_error"
    UNKNOWN_ERROR = "unknown_error"


class ErrorSeverity(Enum):
    """Severity levels for errors."""

    RECOVERABLE = "recoverable"
    FATAL = "fatal"
    TRANSIENT = "transient"


@dataclass
class ErrorContext:
    """Context information about an error."""

    error_type: ErrorType
    severity: ErrorSeverity
    message: str
    original_exception: Optional[Exception] = None
    retry_count: int = 0
    max_retries: int = 3
    backoff_seconds: float = 1.0

    def should_retry(self) -> bool:
        """Determine if the operation should be retried."""
        if self.severity == ErrorSeverity.FATAL:
            return False
        if self.retry_count >= self.max_retries:
            return False
        return True

    def get_next_backoff(
        self, multiplier: float = 2.0, jitter_factor: float = 0.1
    ) -> float:
        """Calculate next backoff time with exponential backoff and jitter."""
        backoff = self.backoff_seconds * (multiplier ** self.retry_count)
        jitter = backoff * jitter_factor * random.random()
        return backoff + jitter


class ErrorClassifier:
    """Classifies errors and determines recovery strategies."""

    # Recoverable error patterns
    RECOVERABLE_PATTERNS = {
        "connection": ErrorType.NETWORK_ERROR,
        "timeout": ErrorType.TIMEOUT_ERROR,
        "temporarily unavailable": ErrorType.API_ERROR,
        "service unavailable": ErrorType.API_ERROR,
        "too many requests": ErrorType.RATE_LIMIT_ERROR,
        "429": ErrorType.RATE_LIMIT_ERROR,
    }

    # Fatal error patterns
    FATAL_PATTERNS = {
        "invalid": ErrorType.INVALID_INPUT_ERROR,
        "not found": ErrorType.API_ERROR,
        "404": ErrorType.API_ERROR,
        "unauthorized": ErrorType.API_ERROR,
        "403": ErrorType.API_ERROR,
        "malformed": ErrorType.INVALID_INPUT_ERROR,
    }

    @staticmethod
    def classify_error(
        exception: Exception, error_message: str = ""
    ) -> ErrorContext:
        """Classify an error and return error context."""
        message = str(exception) + " " + error_message
        message_lower = message.lower()

        # Check for fatal errors first
        for pattern, error_type in ErrorClassifier.FATAL_PATTERNS.items():
            if pattern in message_lower:
                return ErrorContext(
                    error_type=error_type,
                    severity=ErrorSeverity.FATAL,
                    message=message,
                    original_exception=exception,
                )

        # Check for recoverable errors
        for pattern, error_type in ErrorClassifier.RECOVERABLE_PATTERNS.items():
            if pattern in message_lower:
                severity = (
                    ErrorSeverity.TRANSIENT
                    if error_type == ErrorType.RATE_LIMIT_ERROR
                    else ErrorSeverity.RECOVERABLE
                )
                return ErrorContext(
                    error_type=error_type,
                    severity=severity,
                    message=message,
                    original_exception=exception,
                )

        # Default to recoverable unknown error
        return ErrorContext(
            error_type=ErrorType.UNKNOWN_ERROR,
            severity=ErrorSeverity.RECOVERABLE,
            message=message,
            original_exception=exception,
        )

    @staticmethod
    def classify_http_error(status_code: int, response_text: str = "") -> ErrorContext:
        """Classify HTTP errors based on status code."""
        if status_code >= 500:
            return ErrorContext(
                error_type=ErrorType.API_ERROR,
                severity=ErrorSeverity.RECOVERABLE,
                message=f"Server error: {status_code}",
            )
        elif status_code == 429:
            return ErrorContext(
                error_type=ErrorType.RATE_LIMIT_ERROR,
                severity=ErrorSeverity.TRANSIENT,
                message="Rate limit exceeded",
            )
        elif status_code == 408 or status_code == 504:
            return ErrorContext(
                error_type=ErrorType.TIMEOUT_ERROR,
                severity=ErrorSeverity.RECOVERABLE,
                message=f"Timeout: {status_code}",
            )
        elif status_code in (400, 401, 403, 404):
            return ErrorContext(
                error_type=ErrorType.INVALID_INPUT_ERROR,
                severity=ErrorSeverity.FATAL,
                message=f"Client error: {status_code}",
            )
        else:
            return ErrorContext(
                error_type=ErrorType.UNKNOWN_ERROR,
                severity=ErrorSeverity.RECOVERABLE,
                message=f"HTTP error: {status_code}",
            )


class RetryPolicy:
    """Defines retry behavior for operations."""

    def __init__(
        self,
        max_retries: int = 3,
        initial_backoff: float = 1.0,
        max_backoff: float = 60.0,
        backoff_multiplier: float = 2.0,
        jitter_factor: float = 0.1,
    ):
        """Initialize retry policy."""
        self.max_retries = max_retries
        self.initial_backoff = initial_backoff
        self.max_backoff = max_backoff
        self.backoff_multiplier = backoff_multiplier
        self.jitter_factor = jitter_factor

    def get_backoff_time(self, retry_count: int) -> float:
        """Calculate backoff time for a retry attempt."""
        backoff = self.initial_backoff * (self.backoff_multiplier ** retry_count)
        backoff = min(backoff, self.max_backoff)
        jitter = backoff * self.jitter_factor * random.random()
        return backoff + jitter


class ErrorRecoveryHandler:
    """Handles error recovery and retry logic."""

    def __init__(self, retry_policy: Optional[RetryPolicy] = None):
        """Initialize error recovery handler."""
        self.retry_policy = retry_policy or RetryPolicy()
        self.error_history: list[ErrorContext] = []

    async def execute_with_retry(
        self,
        operation: Callable[..., Any],
        *args: Any,
        operation_name: str = "operation",
        **kwargs: Any,
    ) -> tuple[bool, Any, Optional[ErrorContext]]:
        """Execute an operation with retry logic.

        Returns:
            Tuple of (success, result, error_context)
        """
        error_context = None

        for attempt in range(self.retry_policy.max_retries + 1):
            try:
                result = await operation(*args, **kwargs)
                if attempt > 0:
                    logger.info(
                        f"{operation_name} succeeded on retry attempt {attempt}"
                    )
                return True, result, None
            except Exception as e:
                error_context = ErrorClassifier.classify_error(e)
                error_context.retry_count = attempt
                error_context.max_retries = self.retry_policy.max_retries
                self.error_history.append(error_context)

                logger.warning(
                    f"{operation_name} failed (attempt {attempt + 1}): "
                    f"{error_context.error_type.value} - {error_context.message}"
                )

                if not error_context.should_retry():
                    logger.error(
                        f"{operation_name} failed permanently: {error_context.message}"
                    )
                    return False, None, error_context

                if attempt < self.retry_policy.max_retries:
                    backoff = self.retry_policy.get_backoff_time(attempt)
                    logger.info(
                        f"Retrying {operation_name} in {backoff:.2f} seconds..."
                    )
                    await asyncio.sleep(backoff)

        return False, None, error_context

    def get_error_summary(self) -> dict[str, Any]:
        """Get summary of errors encountered."""
        if not self.error_history:
            return {"total_errors": 0}

        error_types = {}
        for error in self.error_history:
            error_type = error.error_type.value
            error_types[error_type] = error_types.get(error_type, 0) + 1

        return {
            "total_errors": len(self.error_history),
            "error_types": error_types,
            "last_error": {
                "type": self.error_history[-1].error_type.value,
                "message": self.error_history[-1].message,
            },
        }

    def clear_history(self) -> None:
        """Clear error history."""
        self.error_history.clear()


class ResumptionDecisionEngine:
    """Determines whether and how to resume an interrupted operation."""

    def __init__(self, session_timeout: int = 3600):
        """Initialize resumption decision engine."""
        self.session_timeout = session_timeout

    def should_resume(
        self,
        error_context: ErrorContext,
        time_since_interruption: float,
        checkpoint_available: bool,
    ) -> bool:
        """Determine if operation should be resumed.

        Args:
            error_context: Context of the error that caused interruption
            time_since_interruption: Seconds since interruption occurred
            checkpoint_available: Whether a checkpoint exists for resumption

        Returns:
            True if operation should be resumed, False otherwise
        """
        # Don't resume if session has expired
        if time_since_interruption > self.session_timeout:
            logger.warning("Session expired, cannot resume")
            return False

        # Don't resume if no checkpoint available
        if not checkpoint_available:
            logger.warning("No checkpoint available, cannot resume")
            return False

        # Don't resume for fatal errors
        if error_context.severity == ErrorSeverity.FATAL:
            logger.warning(
                f"Fatal error encountered, cannot resume: {error_context.message}"
            )
            return False

        # Resume for recoverable and transient errors
        return True

    def get_resumption_strategy(
        self, error_context: ErrorContext, checkpoint_number: int
    ) -> dict[str, Any]:
        """Get resumption strategy based on error type.

        Returns:
            Dictionary with resumption strategy details
        """
        strategy = {
            "checkpoint_number": checkpoint_number,
            "skip_failed_item": False,
            "increase_timeout": False,
            "reduce_batch_size": False,
        }

        if error_context.error_type == ErrorType.RATE_LIMIT_ERROR:
            strategy["increase_timeout"] = True
            strategy["reduce_batch_size"] = True
        elif error_context.error_type == ErrorType.TIMEOUT_ERROR:
            strategy["increase_timeout"] = True
        elif error_context.error_type == ErrorType.NETWORK_ERROR:
            strategy["skip_failed_item"] = False

        return strategy
