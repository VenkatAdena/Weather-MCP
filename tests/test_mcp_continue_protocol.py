"""Integration Tests for MCP Continue Protocol

Tests verifying continue/resume commands work correctly through the MCP protocol end-to-end.
"""

import asyncio
import tempfile
from pathlib import Path

import pytest

from src.session_manager import SessionManager
from src.weather_fetch_handler import WeatherFetchHandler


@pytest.fixture
async def setup():
    """Set up test fixtures."""
    with tempfile.TemporaryDirectory() as tmpdir:
        config_path = Path(tmpdir) / "config.yaml"
        config_path.write_text(
            """
session_timeout: 3600
max_retries: 3
checkpoint_interval: 10
storage_backend: memory
enable_logging: false
"""
        )

        manager = SessionManager(str(config_path))
        handler = WeatherFetchHandler(manager)

        yield manager, handler


class TestMCPContinueProtocol:
    """Test MCP protocol integration for continue/resume."""

    @pytest.mark.asyncio
    async def test_fetch_alerts_creates_session(self, setup):
        """Test that fetching alerts creates a session."""
        manager, handler = setup

        # This would normally be called through MCP
        result, session = await handler.fetch_alerts("CA")

        assert session is not None
        assert session.session_id is not None
        assert session.fetch_type == "alerts"
        assert session.state_code == "CA"

    @pytest.mark.asyncio
    async def test_session_status_command(self, setup):
        """Test weather.session.status MCP command."""
        manager, handler = setup

        # Create a session
        session = await manager.create_session(
            fetch_type="alerts", state_code="NY"
        )

        # Get session status
        progress = await manager.get_session_progress(session.session_id)

        assert progress is not None
        assert progress["session_id"] == session.session_id
        assert progress["status"] == "active"

    @pytest.mark.asyncio
    async def test_continue_fetch_command(self, setup):
        """Test weather.fetch.continue MCP command."""
        manager, handler = setup

        # Create a session
        session = await manager.create_session(
            fetch_type="alerts", state_code="TX"
        )

        # Add a checkpoint
        await manager.create_checkpoint(
            session.session_id,
            {"state": "TX", "alerts_processed": 5},
            items_processed=5,
            total_items=10,
        )

        # Continue the fetch
        result, continued_session = await handler.continue_fetch(session.session_id)

        assert continued_session is not None
        assert continued_session.session_id == session.session_id

    @pytest.mark.asyncio
    async def test_session_cancel_command(self, setup):
        """Test weather.session.cancel MCP command."""
        manager, handler = setup

        # Create a session
        session = await manager.create_session(fetch_type="forecast")

        # Cancel the session
        success = await manager.cancel_session(session.session_id)
        assert success

        # Verify session is cancelled
        cancelled_session = await manager.get_session(session.session_id)
        assert cancelled_session.status == "cancelled"

    @pytest.mark.asyncio
    async def test_multiple_sessions_concurrent(self, setup):
        """Test handling multiple concurrent sessions."""
        manager, handler = setup

        # Create multiple sessions
        sessions = []
        for i in range(3):
            session = await manager.create_session(
                fetch_type="alerts", state_code=f"S{i}"
            )
            sessions.append(session)

        # Verify all sessions exist
        for session in sessions:
            retrieved = await manager.get_session(session.session_id)
            assert retrieved is not None
            assert retrieved.session_id == session.session_id

    @pytest.mark.asyncio
    async def test_session_expiration_handling(self, setup):
        """Test handling of expired sessions."""
        manager, handler = setup

        # Create a session
        session = await manager.create_session(fetch_type="alerts")

        # Try to continue an expired session (simulate expiration)
        # This would normally happen after timeout
        result, continued_session = await handler.continue_fetch(session.session_id)

        # Should still work since session hasn't actually expired
        assert continued_session is not None

    @pytest.mark.asyncio
    async def test_checkpoint_progress_tracking(self, setup):
        """Test checkpoint progress tracking through MCP."""
        manager, handler = setup

        # Create a session
        session = await manager.create_session(fetch_type="forecast")

        # Create multiple checkpoints
        for i in range(1, 4):
            await manager.create_checkpoint(
                session.session_id,
                {"step": i},
                items_processed=i * 10,
                total_items=30,
            )

        # Get progress
        progress = await manager.get_session_progress(session.session_id)

        assert progress["checkpoints_created"] == 3
        assert progress["items_processed"] == 30
        assert progress["total_items"] == 30

    @pytest.mark.asyncio
    async def test_session_metadata_preservation(self, setup):
        """Test that session metadata is preserved across operations."""
        manager, handler = setup

        # Create a session with metadata
        session = await manager.create_session(
            fetch_type="forecast_global",
            latitude=28.6139,
            longitude=77.2090,
            metadata={"city": "New Delhi", "country": "India"},
        )

        # Retrieve and verify metadata
        retrieved = await manager.get_session(session.session_id)

        assert retrieved.latitude == 28.6139
        assert retrieved.longitude == 77.2090
        assert retrieved.metadata["city"] == "New Delhi"

    @pytest.mark.asyncio
    async def test_partial_data_accumulation(self, setup):
        """Test partial data accumulation in sessions."""
        manager, handler = setup

        # Create a session
        session = await manager.create_session(fetch_type="alerts")

        # Update partial data
        session.partial_data = {"alerts_count": 5}
        await manager.update_session(session)

        # Retrieve and verify
        retrieved = await manager.get_session(session.session_id)
        assert retrieved.partial_data["alerts_count"] == 5

    @pytest.mark.asyncio
    async def test_error_handling_in_continue(self, setup):
        """Test error handling when continuing a fetch."""
        manager, handler = setup

        # Try to continue non-existent session
        result, session = await handler.continue_fetch("non-existent-session")

        assert session is None
        assert "not found" in result.lower() or "expired" in result.lower()

    @pytest.mark.asyncio
    async def test_session_status_transitions(self, setup):
        """Test session status transitions."""
        manager, handler = setup

        # Create a session
        session = await manager.create_session(fetch_type="alerts")
        assert session.status == "active"

        # Update status to completed
        session.status = "completed"
        await manager.update_session(session)

        # Verify status change
        retrieved = await manager.get_session(session.session_id)
        assert retrieved.status == "completed"

    @pytest.mark.asyncio
    async def test_checkpoint_ordering(self, setup):
        """Test that checkpoints are ordered correctly."""
        manager, handler = setup

        # Create a session
        session = await manager.create_session(fetch_type="forecast")

        # Create checkpoints out of order (simulate concurrent updates)
        for i in [1, 3, 2]:
            await manager.create_checkpoint(
                session.session_id,
                {"order": i},
                items_processed=i * 10,
            )

        # Retrieve and verify ordering
        retrieved = await manager.get_session(session.session_id)
        checkpoints = retrieved.checkpoints

        assert len(checkpoints) == 3
        assert checkpoints[0].checkpoint_number == 1
        assert checkpoints[1].checkpoint_number == 2
        assert checkpoints[2].checkpoint_number == 3


class TestMCPResponseFormats:
    """Test MCP response format compliance."""

    @pytest.mark.asyncio
    async def test_session_status_response_format(self, setup):
        """Test that session status response follows MCP format."""
        manager, handler = setup

        session = await manager.create_session(fetch_type="alerts")
        progress = await manager.get_session_progress(session.session_id)

        # Verify response contains required fields
        assert "session_id" in progress
        assert "status" in progress
        assert "checkpoints_created" in progress
        assert "created_at" in progress

    @pytest.mark.asyncio
    async def test_continue_response_format(self, setup):
        """Test that continue response follows expected format."""
        manager, handler = setup

        session = await manager.create_session(fetch_type="alerts")
        result, continued_session = await handler.continue_fetch(session.session_id)

        # Verify response format
        assert isinstance(result, str)
        assert continued_session is not None
        assert hasattr(continued_session, "session_id")
        assert hasattr(continued_session, "status")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
