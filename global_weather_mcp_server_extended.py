"""Extended Global Weather MCP Server with Continue/Resume Support

This module extends the base weather MCP server with session management,
checkpointing, and continue/resume capabilities for interrupted operations.
"""

import json
import logging
from typing import Any, Optional

from mcp.server.fastmcp import FastMCP

from src.session_manager import SessionManager
from src.weather_fetch_handler import WeatherFetchHandler

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize FastMCP server
mcp = FastMCP("global-weather")

# Initialize session manager and weather fetch handler
session_manager = SessionManager("./config/session_config.yaml")
weather_handler = WeatherFetchHandler(session_manager)


# ============================================================================
# Original Weather Tools (Backward Compatible)
# ============================================================================


@mcp.tool()
async def get_alerts(state: str) -> str:
    """Get weather alerts for a US state.

    Args:
        state: Two-letter US state code (e.g. CA, NY)
    """
    result, session = await weather_handler.fetch_alerts(state)
    return result


@mcp.tool()
async def get_forecast(latitude: float, longitude: float) -> str:
    """Get weather forecast for a location.

    Args:
        latitude: Latitude of the location
        longitude: Longitude of the location
    """
    result, session = await weather_handler.fetch_forecast(latitude, longitude)
    return result


@mcp.tool()
async def get_forecast_global(latitude: float, longitude: float) -> str:
    """Get weather forecast for any location worldwide including India.

    Uses the Open-Meteo API (free, no API key required).

    Args:
        latitude: Latitude of the location (e.g. 28.6139 for New Delhi)
        longitude: Longitude of the location (e.g. 77.2090 for New Delhi)
    """
    result, session = await weather_handler.fetch_forecast_global(
        latitude, longitude
    )
    return result


# ============================================================================
# New Continue/Resume Tools
# ============================================================================


@mcp.tool()
async def weather_fetch_alerts_with_session(state: str) -> str:
    """Get weather alerts for a US state with session tracking.

    Returns a JSON response containing the alerts and session information
    for potential resumption if the operation is interrupted.

    Args:
        state: Two-letter US state code (e.g. CA, NY)

    Returns:
        JSON string with alerts and session_id for resumption
    """
    result, session = await weather_handler.fetch_alerts(state)

    response = {
        "success": session.status == "completed" if session else False,
        "alerts": result,
        "session_id": session.session_id if session else None,
        "status": session.status if session else "failed",
    }

    return json.dumps(response)


@mcp.tool()
async def weather_fetch_forecast_with_session(
    latitude: float, longitude: float
) -> str:
    """Get weather forecast with session tracking for resumption.

    Args:
        latitude: Latitude of the location
        longitude: Longitude of the location

    Returns:
        JSON string with forecast and session_id for resumption
    """
    result, session = await weather_handler.fetch_forecast(latitude, longitude)

    response = {
        "success": session.status == "completed" if session else False,
        "forecast": result,
        "session_id": session.session_id if session else None,
        "status": session.status if session else "failed",
    }

    return json.dumps(response)


@mcp.tool()
async def weather_fetch_global_with_session(
    latitude: float, longitude: float
) -> str:
    """Get global weather forecast with session tracking for resumption.

    Args:
        latitude: Latitude of the location
        longitude: Longitude of the location

    Returns:
        JSON string with forecast and session_id for resumption
    """
    result, session = await weather_handler.fetch_forecast_global(
        latitude, longitude
    )

    response = {
        "success": session.status == "completed" if session else False,
        "forecast": result,
        "session_id": session.session_id if session else None,
        "status": session.status if session else "failed",
    }

    return json.dumps(response)


@mcp.tool()
async def weather_fetch_continue(session_id: str) -> str:
    """Continue a previously interrupted weather fetch operation.

    This tool resumes a fetch operation from its last checkpoint,
    allowing interrupted operations to be completed without starting over.

    Args:
        session_id: The session ID from a previous fetch operation

    Returns:
        JSON string with resumed fetch results and updated session status
    """
    result, session = await weather_handler.continue_fetch(session_id)

    if not session:
        return json.dumps(
            {
                "success": False,
                "error": result,
                "session_id": session_id,
            }
        )

    response = {
        "success": session.status == "completed",
        "result": result,
        "session_id": session.session_id,
        "status": session.status,
        "progress": session.get_progress(),
    }

    return json.dumps(response)


@mcp.tool()
async def weather_session_status(session_id: str) -> str:
    """Get the status and progress of a weather fetch session.

    Args:
        session_id: The session ID to check

    Returns:
        JSON string with session status, progress, and checkpoint information
    """
    progress = await session_manager.get_session_progress(session_id)

    if not progress:
        return json.dumps(
            {
                "success": False,
                "error": "Session not found or expired",
                "session_id": session_id,
            }
        )

    return json.dumps(
        {
            "success": True,
            "session_id": session_id,
            "progress": progress,
        }
    )


@mcp.tool()
async def weather_session_cancel(session_id: str) -> str:
    """Cancel an active weather fetch session.

    Args:
        session_id: The session ID to cancel

    Returns:
        JSON string with cancellation status
    """
    success = await session_manager.cancel_session(session_id)

    return json.dumps(
        {
            "success": success,
            "session_id": session_id,
            "message": (
                "Session cancelled successfully"
                if success
                else "Session not found or already completed"
            ),
        }
    )


@mcp.tool()
async def weather_cleanup_expired_sessions() -> str:
    """Clean up expired sessions from storage.

    This tool removes sessions that have exceeded their timeout period.
    Useful for maintenance and freeing up storage space.

    Returns:
        JSON string with cleanup statistics
    """
    count = await session_manager.cleanup_expired_sessions()

    return json.dumps(
        {
            "success": True,
            "expired_sessions_removed": count,
            "message": f"Cleaned up {count} expired sessions",
        }
    )


def main():
    """Initialize and run the extended MCP server."""
    logger.info("Starting Global Weather MCP Server with Continue/Resume Support")
    logger.info(f"Session storage backend: {session_manager.config.get('storage_backend', 'memory')}")
    logger.info(f"Session timeout: {session_manager.config.get('session_timeout', 3600)} seconds")
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
