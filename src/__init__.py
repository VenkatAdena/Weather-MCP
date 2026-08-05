"""Weather MCP Server - Continue/Resume Feature Implementation

This package contains the session management, error recovery, and weather fetch
handler modules for implementing the continue/resume feature in the Weather MCP server.
"""

from src.error_recovery import (
    ErrorClassifier,
    ErrorContext,
    ErrorRecoveryHandler,
    ErrorSeverity,
    ErrorType,
    ResumptionDecisionEngine,
    RetryPolicy,
)
from src.session_manager import (
    Checkpoint,
    FileSessionStorage,
    InMemorySessionStorage,
    Session,
    SessionManager,
    SessionStorage,
    SQLiteSessionStorage,
)
from src.weather_fetch_handler import WeatherFetchHandler

__all__ = [
    # Session Management
    "Session",
    "Checkpoint",
    "SessionManager",
    "SessionStorage",
    "InMemorySessionStorage",
    "FileSessionStorage",
    "SQLiteSessionStorage",
    # Error Recovery
    "ErrorType",
    "ErrorSeverity",
    "ErrorContext",
    "ErrorClassifier",
    "RetryPolicy",
    "ErrorRecoveryHandler",
    "ResumptionDecisionEngine",
    # Weather Fetch
    "WeatherFetchHandler",
]
