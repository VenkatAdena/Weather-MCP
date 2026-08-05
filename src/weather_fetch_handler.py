"""Weather Fetch Handler Module

Refactored weather fetch logic to support checkpointing, resumption from last state,
and partial data handling for interrupted operations.
"""

import logging
from typing import Any, Optional

import httpx

from src.error_recovery import ErrorRecoveryHandler, RetryPolicy
from src.session_manager import Session, SessionManager

logger = logging.getLogger(__name__)

# Constants
NWS_API_BASE = "https://api.weather.gov"
OPEN_METEO_API_BASE = "https://api.open-meteo.com/v1"
USER_AGENT = "global-weather-mcp-server/1.0"


class WeatherFetchHandler:
    """Handles weather data fetching with checkpoint and resumption support."""

    def __init__(
        self,
        session_manager: SessionManager,
        retry_policy: Optional[RetryPolicy] = None,
    ):
        """Initialize weather fetch handler."""
        self.session_manager = session_manager
        self.retry_policy = retry_policy or RetryPolicy()
        self.error_handler = ErrorRecoveryHandler(self.retry_policy)
        logger.info("Weather fetch handler initialized")

    async def make_nws_request(self, url: str) -> dict[str, Any] | None:
        """Make a request to the NWS API with proper error handling."""
        headers = {"User-Agent": USER_AGENT, "Accept": "application/geo+json"}

        async def _request():
            async with httpx.AsyncClient() as client:
                response = await client.get(url, headers=headers, timeout=30.0)
                response.raise_for_status()
                return response.json()

        success, result, error_context = await self.error_handler.execute_with_retry(
            _request, operation_name=f"NWS request to {url}"
        )

        if not success:
            logger.error(f"Failed to fetch from NWS: {error_context.message}")
            return None

        return result

    async def make_open_meteo_request(self, url: str) -> dict[str, Any] | None:
        """Make a request to the Open-Meteo API."""

        async def _request():
            async with httpx.AsyncClient() as client:
                response = await client.get(url, timeout=30.0)
                response.raise_for_status()
                return response.json()

        success, result, error_context = await self.error_handler.execute_with_retry(
            _request, operation_name=f"Open-Meteo request to {url}"
        )

        if not success:
            logger.error(f"Failed to fetch from Open-Meteo: {error_context.message}")
            return None

        return result

    def format_alert(self, feature: dict) -> str:
        """Format an alert feature into a readable string."""
        props = feature["properties"]
        return f"""
Event: {props.get("event", "Unknown")}
Area: {props.get("areaDesc", "Unknown")}
Severity: {props.get("severity", "Unknown")}
Description: {props.get("description", "No description available")}
Instructions: {props.get("instruction", "No specific instructions provided")}
"""

    async def fetch_alerts(
        self,
        state: str,
        session_id: Optional[str] = None,
        resume_from_checkpoint: Optional[int] = None,
    ) -> tuple[str, Optional[Session]]:
        """Fetch weather alerts for a US state with checkpoint support.

        Args:
            state: Two-letter US state code
            session_id: Optional session ID for resumption
            resume_from_checkpoint: Optional checkpoint number to resume from

        Returns:
            Tuple of (formatted_alerts, session)
        """
        # Create or retrieve session
        if session_id:
            session = await self.session_manager.get_session(session_id)
            if not session:
                return "Session not found or expired.", None
        else:
            session = await self.session_manager.create_session(
                fetch_type="alerts", state_code=state
            )

        try:
            url = f"{NWS_API_BASE}/alerts/active/area/{state}"
            data = await self.make_nws_request(url)

            if not data or "features" not in data:
                session.status = "failed"
                await self.session_manager.update_session(session)
                return "Unable to fetch alerts or no alerts found.", session

            if not data["features"]:
                session.status = "completed"
                await self.session_manager.update_session(session)
                return "No active alerts for this state.", session

            # Process alerts with checkpointing
            alerts = []
            checkpoint_interval = self.session_manager.config.get(
                "checkpoint_interval", 100
            )

            for idx, feature in enumerate(data["features"]):
                alerts.append(self.format_alert(feature))

                # Create checkpoint every N items
                if (idx + 1) % checkpoint_interval == 0:
                    checkpoint_data = {
                        "state": state,
                        "alerts_processed": idx + 1,
                        "total_alerts": len(data["features"]),
                    }
                    await self.session_manager.create_checkpoint(
                        session.session_id,
                        checkpoint_data,
                        items_processed=idx + 1,
                        total_items=len(data["features"]),
                    )
                    logger.debug(
                        f"Created checkpoint for alerts fetch: {idx + 1}/{len(data['features'])}"
                    )

            # Create final checkpoint
            checkpoint_data = {
                "state": state,
                "alerts_processed": len(data["features"]),
                "total_alerts": len(data["features"]),
            }
            await self.session_manager.create_checkpoint(
                session.session_id,
                checkpoint_data,
                items_processed=len(data["features"]),
                total_items=len(data["features"]),
            )

            session.status = "completed"
            session.partial_data = {"alerts_count": len(alerts)}
            await self.session_manager.update_session(session)

            result = "\n---\n".join(alerts)
            return result, session

        except Exception as e:
            logger.error(f"Error fetching alerts: {e}")
            session.status = "failed"
            session.metadata["error"] = str(e)
            await self.session_manager.update_session(session)
            return f"Error fetching alerts: {str(e)}", session

    async def fetch_forecast(
        self,
        latitude: float,
        longitude: float,
        session_id: Optional[str] = None,
        resume_from_checkpoint: Optional[int] = None,
    ) -> tuple[str, Optional[Session]]:
        """Fetch NWS forecast with checkpoint support.

        Args:
            latitude: Latitude of the location
            longitude: Longitude of the location
            session_id: Optional session ID for resumption
            resume_from_checkpoint: Optional checkpoint number to resume from

        Returns:
            Tuple of (formatted_forecast, session)
        """
        # Create or retrieve session
        if session_id:
            session = await self.session_manager.get_session(session_id)
            if not session:
                return "Session not found or expired.", None
        else:
            session = await self.session_manager.create_session(
                fetch_type="forecast", latitude=latitude, longitude=longitude
            )

        try:
            # Step 1: Get the forecast grid endpoint
            points_url = f"{NWS_API_BASE}/points/{latitude},{longitude}"
            points_data = await self.make_nws_request(points_url)

            if not points_data:
                session.status = "failed"
                await self.session_manager.update_session(session)
                return "Unable to fetch forecast data for this location.", session

            # Create checkpoint after points fetch
            checkpoint_data = {
                "latitude": latitude,
                "longitude": longitude,
                "step": "points_fetched",
            }
            await self.session_manager.create_checkpoint(
                session.session_id, checkpoint_data, items_processed=1, total_items=2
            )

            # Step 2: Get the forecast URL from the points response
            forecast_url = points_data["properties"]["forecast"]
            forecast_data = await self.make_nws_request(forecast_url)

            if not forecast_data:
                session.status = "failed"
                await self.session_manager.update_session(session)
                return "Unable to fetch detailed forecast.", session

            # Format the periods into a readable forecast
            periods = forecast_data["properties"]["periods"]
            forecasts = []
            for idx, period in enumerate(periods[:5]):  # Only show next 5 periods
                forecast = f"""
{period["name"]}:
Temperature: {period["temperature"]} deg {period["temperatureUnit"]}
Wind: {period["windSpeed"]} {period["windDirection"]}
Forecast: {period["detailedForecast"]}
"""
                forecasts.append(forecast)

            # Create final checkpoint
            checkpoint_data = {
                "latitude": latitude,
                "longitude": longitude,
                "step": "forecast_completed",
                "periods_processed": len(forecasts),
            }
            await self.session_manager.create_checkpoint(
                session.session_id,
                checkpoint_data,
                items_processed=2,
                total_items=2,
            )

            session.status = "completed"
            session.partial_data = {"periods_count": len(forecasts)}
            await self.session_manager.update_session(session)

            result = "\n---\n".join(forecasts)
            return result, session

        except Exception as e:
            logger.error(f"Error fetching forecast: {e}")
            session.status = "failed"
            session.metadata["error"] = str(e)
            await self.session_manager.update_session(session)
            return f"Error fetching forecast: {str(e)}", session

    async def fetch_forecast_global(
        self,
        latitude: float,
        longitude: float,
        session_id: Optional[str] = None,
        resume_from_checkpoint: Optional[int] = None,
    ) -> tuple[str, Optional[Session]]:
        """Fetch global forecast from Open-Meteo with checkpoint support.

        Args:
            latitude: Latitude of the location
            longitude: Longitude of the location
            session_id: Optional session ID for resumption
            resume_from_checkpoint: Optional checkpoint number to resume from

        Returns:
            Tuple of (formatted_forecast, session)
        """
        # Create or retrieve session
        if session_id:
            session = await self.session_manager.get_session(session_id)
            if not session:
                return "Session not found or expired.", None
        else:
            session = await self.session_manager.create_session(
                fetch_type="forecast_global", latitude=latitude, longitude=longitude
            )

        try:
            url = (
                f"{OPEN_METEO_API_BASE}/forecast"
                f"?latitude={latitude}&longitude={longitude}"
                f"&current=temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code"
                f"&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,weather_code"
                f"&timezone=auto&forecast_days=5"
            )

            data = await self.make_open_meteo_request(url)

            if not data:
                session.status = "failed"
                await self.session_manager.update_session(session)
                return "Unable to fetch forecast data. Please check the coordinates.", session

            # Create checkpoint after data fetch
            checkpoint_data = {
                "latitude": latitude,
                "longitude": longitude,
                "step": "data_fetched",
            }
            await self.session_manager.create_checkpoint(
                session.session_id, checkpoint_data, items_processed=1, total_items=2
            )

            current = data.get("current", {})
            daily = data.get("daily", {})
            timezone = data.get("timezone", "Unknown")

            current_section = f"""Current Conditions (Timezone: {timezone}):
Temperature: {current.get("temperature_2m", "N/A")} deg C
Humidity: {current.get("relative_humidity_2m", "N/A")}%
Wind Speed: {current.get("wind_speed_10m", "N/A")} km/h
"""

            days = daily.get("time", [])
            max_temps = daily.get("temperature_2m_max", [])
            min_temps = daily.get("temperature_2m_min", [])
            precipitation = daily.get("precipitation_sum", [])

            daily_lines = []
            for i, day in enumerate(days):
                daily_lines.append(
                    f"{day}: Max {max_temps[i]} deg C / Min {min_temps[i]} deg C | Rain: {precipitation[i]} mm"
                )

            # Create final checkpoint
            checkpoint_data = {
                "latitude": latitude,
                "longitude": longitude,
                "step": "forecast_completed",
                "days_processed": len(daily_lines),
            }
            await self.session_manager.create_checkpoint(
                session.session_id,
                checkpoint_data,
                items_processed=2,
                total_items=2,
            )

            session.status = "completed"
            session.partial_data = {"days_count": len(daily_lines)}
            await self.session_manager.update_session(session)

            daily_section = "5-Day Forecast:\n" + "\n".join(daily_lines)
            result = current_section + "\n" + daily_section
            return result, session

        except Exception as e:
            logger.error(f"Error fetching global forecast: {e}")
            session.status = "failed"
            session.metadata["error"] = str(e)
            await self.session_manager.update_session(session)
            return f"Error fetching forecast: {str(e)}", session

    async def continue_fetch(
        self, session_id: str
    ) -> tuple[str, Optional[Session]]:
        """Continue a previously interrupted fetch operation.

        Args:
            session_id: ID of the session to continue

        Returns:
            Tuple of (result, session)
        """
        session = await self.session_manager.get_session(session_id)
        if not session:
            return "Session not found or expired.", None

        if session.status == "completed":
            return "Session already completed.", session

        if session.is_expired():
            session.status = "expired"
            await self.session_manager.update_session(session)
            return "Session has expired.", session

        # Get the last checkpoint
        last_checkpoint = session.get_last_checkpoint()
        checkpoint_number = last_checkpoint.checkpoint_number if last_checkpoint else 0

        logger.info(
            f"Resuming session {session_id} from checkpoint {checkpoint_number}"
        )

        # Resume based on fetch type
        if session.fetch_type == "alerts":
            return await self.fetch_alerts(
                session.state_code,
                session_id=session_id,
                resume_from_checkpoint=checkpoint_number,
            )
        elif session.fetch_type == "forecast":
            return await self.fetch_forecast(
                session.latitude,
                session.longitude,
                session_id=session_id,
                resume_from_checkpoint=checkpoint_number,
            )
        elif session.fetch_type == "forecast_global":
            return await self.fetch_forecast_global(
                session.latitude,
                session.longitude,
                session_id=session_id,
                resume_from_checkpoint=checkpoint_number,
            )
        else:
            return f"Unknown fetch type: {session.fetch_type}", session
