"""Unit Tests for Session Resumption

Tests checkpoint creation, state serialization, and resumption logic
under various interruption scenarios.
"""

import asyncio
import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from src.session_manager import (
    Checkpoint,
    FileSessionStorage,
    InMemorySessionStorage,
    Session,
    SessionManager,
    SQLiteSessionStorage,
)


class TestSessionCreation:
    """Test session creation and lifecycle."""

    @pytest.mark.asyncio
    async def test_create_session_in_memory(self):
        """Test creating a session in memory."""
        storage = InMemorySessionStorage()
        session = Session(
            session_id="test-1",
            fetch_id="fetch-1",
            fetch_type="alerts",
            state_code="CA",
        )

        await storage.create_session(session)
        retrieved = await storage.get_session("test-1")

        assert retrieved is not None
        assert retrieved.session_id == "test-1"
        assert retrieved.fetch_type == "alerts"
        assert retrieved.state_code == "CA"

    @pytest.mark.asyncio
    async def test_session_expiration(self):
        """Test session expiration."""
        storage = InMemorySessionStorage()
        session = Session(
            session_id="test-2",
            fetch_id="fetch-2",
            fetch_type="forecast",
            expires_at=datetime.utcnow() - timedelta(seconds=1),
        )

        await storage.create_session(session)
        retrieved = await storage.get_session("test-2")

        assert retrieved is None

    @pytest.mark.asyncio
    async def test_session_manager_create_session(self):
        """Test SessionManager creating a session."""
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "config.yaml"
            config_path.write_text(
                """
session_timeout: 3600
max_retries: 3
checkpoint_interval: 100
storage_backend: memory
enable_logging: false
"""
            )

            manager = SessionManager(str(config_path))
            session = await manager.create_session(
                fetch_type="alerts", state_code="NY"
            )

            assert session.session_id is not None
            assert session.fetch_type == "alerts"
            assert session.state_code == "NY"
            assert session.status == "active"


class TestCheckpointCreation:
    """Test checkpoint creation and retrieval."""

    @pytest.mark.asyncio
    async def test_create_checkpoint(self):
        """Test creating a checkpoint."""
        storage = InMemorySessionStorage()
        session = Session(
            session_id="test-3",
            fetch_id="fetch-3",
            fetch_type="alerts",
        )
        await storage.create_session(session)

        checkpoint = Checkpoint(
            checkpoint_id="cp-1",
            session_id="test-3",
            checkpoint_number=1,
            created_at=datetime.utcnow(),
            checkpoint_data={"items": 100},
            items_processed=100,
            total_items=500,
        )

        await storage.add_checkpoint("test-3", checkpoint)
        checkpoints = await storage.get_checkpoints("test-3")

        assert len(checkpoints) == 1
        assert checkpoints[0].checkpoint_number == 1
        assert checkpoints[0].items_processed == 100

    @pytest.mark.asyncio
    async def test_multiple_checkpoints(self):
        """Test creating multiple checkpoints."""
        storage = InMemorySessionStorage()
        session = Session(
            session_id="test-4",
            fetch_id="fetch-4",
            fetch_type="forecast",
        )
        await storage.create_session(session)

        for i in range(1, 4):
            checkpoint = Checkpoint(
                checkpoint_id=f"cp-{i}",
                session_id="test-4",
                checkpoint_number=i,
                created_at=datetime.utcnow(),
                checkpoint_data={"batch": i},
                items_processed=i * 100,
                total_items=300,
            )
            await storage.add_checkpoint("test-4", checkpoint)

        checkpoints = await storage.get_checkpoints("test-4")
        assert len(checkpoints) == 3
        assert checkpoints[-1].checkpoint_number == 3


class TestSessionSerialization:
    """Test session state serialization."""

    @pytest.mark.asyncio
    async def test_session_to_dict(self):
        """Test converting session to dictionary."""
        session = Session(
            session_id="test-5",
            fetch_id="fetch-5",
            fetch_type="alerts",
            state_code="TX",
            partial_data={"count": 50},
            metadata={"source": "nws"},
        )

        session_dict = session.to_dict()

        assert session_dict["session_id"] == "test-5"
        assert session_dict["fetch_type"] == "alerts"
        assert session_dict["partial_data"]["count"] == 50
        assert session_dict["metadata"]["source"] == "nws"

    @pytest.mark.asyncio
    async def test_file_storage_serialization(self):
        """Test file storage serialization."""
        with tempfile.TemporaryDirectory() as tmpdir:
            storage = FileSessionStorage(tmpdir)
            session = Session(
                session_id="test-6",
                fetch_id="fetch-6",
                fetch_type="forecast_global",
                latitude=28.6139,
                longitude=77.2090,
                partial_data={"days": 5},
            )

            await storage.create_session(session)
            retrieved = await storage.get_session("test-6")

            assert retrieved is not None
            assert retrieved.latitude == 28.6139
            assert retrieved.longitude == 77.2090
            assert retrieved.partial_data["days"] == 5


class TestSessionResumption:
    """Test session resumption logic."""

    @pytest.mark.asyncio
    async def test_get_last_checkpoint(self):
        """Test retrieving the last checkpoint."""
        session = Session(
            session_id="test-7",
            fetch_id="fetch-7",
            fetch_type="alerts",
        )

        for i in range(1, 4):
            checkpoint = Checkpoint(
                checkpoint_id=f"cp-{i}",
                session_id="test-7",
                checkpoint_number=i,
                created_at=datetime.utcnow(),
                checkpoint_data={"batch": i},
            )
            session.add_checkpoint(checkpoint)

        last_cp = session.get_last_checkpoint()
        assert last_cp is not None
        assert last_cp.checkpoint_number == 3

    @pytest.mark.asyncio
    async def test_session_progress(self):
        """Test getting session progress."""
        session = Session(
            session_id="test-8",
            fetch_id="fetch-8",
            fetch_type="forecast",
        )

        checkpoint = Checkpoint(
            checkpoint_id="cp-1",
            session_id="test-8",
            checkpoint_number=1,
            created_at=datetime.utcnow(),
            checkpoint_data={"step": "completed"},
            items_processed=50,
            total_items=100,
        )
        session.add_checkpoint(checkpoint)

        progress = session.get_progress()

        assert progress["checkpoints_created"] == 1
        assert progress["items_processed"] == 50
        assert progress["total_items"] == 100

    @pytest.mark.asyncio
    async def test_session_manager_get_progress(self):
        """Test SessionManager getting session progress."""
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "config.yaml"
            config_path.write_text(
                """
session_timeout: 3600
storage_backend: memory
"""
            )

            manager = SessionManager(str(config_path))
            session = await manager.create_session(fetch_type="alerts")

            await manager.create_checkpoint(
                session.session_id,
                {"items": 100},
                items_processed=100,
                total_items=500,
            )

            progress = await manager.get_session_progress(session.session_id)

            assert progress is not None
            assert progress["checkpoints_created"] == 1
            assert progress["items_processed"] == 100


class TestStorageBackends:
    """Test different storage backends."""

    @pytest.mark.asyncio
    async def test_sqlite_storage(self):
        """Test SQLite storage backend."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test.db"
            storage = SQLiteSessionStorage(str(db_path))

            session = Session(
                session_id="test-9",
                fetch_id="fetch-9",
                fetch_type="alerts",
                state_code="FL",
            )

            await storage.create_session(session)
            retrieved = await storage.get_session("test-9")

            assert retrieved is not None
            assert retrieved.state_code == "FL"

    @pytest.mark.asyncio
    async def test_sqlite_checkpoint_persistence(self):
        """Test SQLite checkpoint persistence."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test.db"
            storage = SQLiteSessionStorage(str(db_path))

            session = Session(
                session_id="test-10",
                fetch_id="fetch-10",
                fetch_type="forecast",
            )
            await storage.create_session(session)

            checkpoint = Checkpoint(
                checkpoint_id="cp-1",
                session_id="test-10",
                checkpoint_number=1,
                created_at=datetime.utcnow(),
                checkpoint_data={"data": "test"},
                items_processed=50,
                total_items=100,
            )
            await storage.add_checkpoint("test-10", checkpoint)

            # Retrieve in new storage instance
            storage2 = SQLiteSessionStorage(str(db_path))
            checkpoints = await storage2.get_checkpoints("test-10")

            assert len(checkpoints) == 1
            assert checkpoints[0].items_processed == 50

    @pytest.mark.asyncio
    async def test_file_storage_cleanup(self):
        """Test file storage cleanup of expired sessions."""
        with tempfile.TemporaryDirectory() as tmpdir:
            storage = FileSessionStorage(tmpdir)

            # Create expired session
            expired_session = Session(
                session_id="test-11",
                fetch_id="fetch-11",
                fetch_type="alerts",
                expires_at=datetime.utcnow() - timedelta(seconds=1),
            )
            await storage.create_session(expired_session)

            # Create active session
            active_session = Session(
                session_id="test-12",
                fetch_id="fetch-12",
                fetch_type="alerts",
                expires_at=datetime.utcnow() + timedelta(hours=1),
            )
            await storage.create_session(active_session)

            count = await storage.cleanup_expired_sessions()

            assert count == 1
            assert await storage.get_session("test-11") is None
            assert await storage.get_session("test-12") is not None


class TestSessionCancellation:
    """Test session cancellation."""

    @pytest.mark.asyncio
    async def test_cancel_session(self):
        """Test cancelling a session."""
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "config.yaml"
            config_path.write_text("storage_backend: memory")

            manager = SessionManager(str(config_path))
            session = await manager.create_session(fetch_type="alerts")

            success = await manager.cancel_session(session.session_id)
            assert success

            cancelled_session = await manager.get_session(session.session_id)
            assert cancelled_session.status == "cancelled"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
