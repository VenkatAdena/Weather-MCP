"""Session Manager Module

Manages session lifecycle, state serialization, checkpoint creation, and resumption metadata storage.
Supports multiple storage backends: in-memory, file-based, and SQLite database.
"""

import json
import logging
import sqlite3
import uuid
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

import yaml

logger = logging.getLogger(__name__)


@dataclass
class Checkpoint:
    """Represents a checkpoint in a fetch operation."""

    checkpoint_id: str
    session_id: str
    checkpoint_number: int
    created_at: datetime
    checkpoint_data: dict[str, Any]
    items_processed: int = 0
    total_items: Optional[int] = None
    status: str = "completed"

    def to_dict(self) -> dict[str, Any]:
        """Convert checkpoint to dictionary."""
        return {
            "checkpoint_id": self.checkpoint_id,
            "session_id": self.session_id,
            "checkpoint_number": self.checkpoint_number,
            "created_at": self.created_at.isoformat(),
            "checkpoint_data": self.checkpoint_data,
            "items_processed": self.items_processed,
            "total_items": self.total_items,
            "status": self.status,
        }


@dataclass
class Session:
    """Represents a weather fetch session."""

    session_id: str
    fetch_id: str
    fetch_type: str  # 'alerts', 'forecast', 'forecast_global'
    status: str = "active"  # 'active', 'paused', 'completed', 'failed', 'expired'
    created_at: datetime = field(default_factory=datetime.utcnow)
    last_checkpoint_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    state_code: Optional[str] = None
    partial_data: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    checkpoints: list[Checkpoint] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert session to dictionary."""
        return {
            "session_id": self.session_id,
            "fetch_id": self.fetch_id,
            "fetch_type": self.fetch_type,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
            "last_checkpoint_at": (
                self.last_checkpoint_at.isoformat()
                if self.last_checkpoint_at
                else None
            ),
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "state_code": self.state_code,
            "partial_data": self.partial_data,
            "metadata": self.metadata,
            "checkpoints": [cp.to_dict() for cp in self.checkpoints],
        }

    def is_expired(self) -> bool:
        """Check if session has expired."""
        if self.expires_at is None:
            return False
        return datetime.utcnow() > self.expires_at

    def get_last_checkpoint(self) -> Optional[Checkpoint]:
        """Get the most recent checkpoint."""
        if not self.checkpoints:
            return None
        return max(self.checkpoints, key=lambda cp: cp.checkpoint_number)

    def add_checkpoint(self, checkpoint: Checkpoint) -> None:
        """Add a checkpoint to the session."""
        self.checkpoints.append(checkpoint)
        self.last_checkpoint_at = checkpoint.created_at

    def get_progress(self) -> dict[str, Any]:
        """Get session progress information."""
        last_cp = self.get_last_checkpoint()
        return {
            "session_id": self.session_id,
            "status": self.status,
            "checkpoints_created": len(self.checkpoints),
            "last_checkpoint_number": (
                last_cp.checkpoint_number if last_cp else None
            ),
            "items_processed": last_cp.items_processed if last_cp else 0,
            "total_items": last_cp.total_items if last_cp else None,
            "created_at": self.created_at.isoformat(),
            "last_checkpoint_at": (
                self.last_checkpoint_at.isoformat()
                if self.last_checkpoint_at
                else None
            ),
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
        }


class SessionStorage(ABC):
    """Abstract base class for session storage backends."""

    @abstractmethod
    async def create_session(self, session: Session) -> None:
        """Create a new session."""
        pass

    @abstractmethod
    async def get_session(self, session_id: str) -> Optional[Session]:
        """Retrieve a session by ID."""
        pass

    @abstractmethod
    async def update_session(self, session: Session) -> None:
        """Update an existing session."""
        pass

    @abstractmethod
    async def delete_session(self, session_id: str) -> None:
        """Delete a session."""
        pass

    @abstractmethod
    async def add_checkpoint(
        self, session_id: str, checkpoint: Checkpoint
    ) -> None:
        """Add a checkpoint to a session."""
        pass

    @abstractmethod
    async def get_checkpoints(self, session_id: str) -> list[Checkpoint]:
        """Get all checkpoints for a session."""
        pass

    @abstractmethod
    async def cleanup_expired_sessions(self) -> int:
        """Remove expired sessions. Returns count of deleted sessions."""
        pass


class InMemorySessionStorage(SessionStorage):
    """In-memory session storage backend."""

    def __init__(self):
        """Initialize in-memory storage."""
        self.sessions: dict[str, Session] = {}
        logger.info("Initialized in-memory session storage")

    async def create_session(self, session: Session) -> None:
        """Create a new session."""
        self.sessions[session.session_id] = session
        logger.debug(f"Created session {session.session_id}")

    async def get_session(self, session_id: str) -> Optional[Session]:
        """Retrieve a session by ID."""
        session = self.sessions.get(session_id)
        if session and session.is_expired():
            await self.delete_session(session_id)
            return None
        return session

    async def update_session(self, session: Session) -> None:
        """Update an existing session."""
        self.sessions[session.session_id] = session
        logger.debug(f"Updated session {session.session_id}")

    async def delete_session(self, session_id: str) -> None:
        """Delete a session."""
        if session_id in self.sessions:
            del self.sessions[session_id]
            logger.debug(f"Deleted session {session_id}")

    async def add_checkpoint(
        self, session_id: str, checkpoint: Checkpoint
    ) -> None:
        """Add a checkpoint to a session."""
        session = self.sessions.get(session_id)
        if session:
            session.add_checkpoint(checkpoint)
            logger.debug(
                f"Added checkpoint {checkpoint.checkpoint_number} to session {session_id}"
            )

    async def get_checkpoints(self, session_id: str) -> list[Checkpoint]:
        """Get all checkpoints for a session."""
        session = self.sessions.get(session_id)
        return session.checkpoints if session else []

    async def cleanup_expired_sessions(self) -> int:
        """Remove expired sessions."""
        expired_ids = [
            sid
            for sid, session in self.sessions.items()
            if session.is_expired()
        ]
        for sid in expired_ids:
            await self.delete_session(sid)
        if expired_ids:
            logger.info(f"Cleaned up {len(expired_ids)} expired sessions")
        return len(expired_ids)


class FileSessionStorage(SessionStorage):
    """File-based session storage backend."""

    def __init__(self, storage_path: str = "./data/sessions"):
        """Initialize file-based storage."""
        self.storage_path = Path(storage_path)
        self.storage_path.mkdir(parents=True, exist_ok=True)
        logger.info(f"Initialized file-based session storage at {storage_path}")

    def _get_session_file(self, session_id: str) -> Path:
        """Get the file path for a session."""
        return self.storage_path / f"{session_id}.json"

    async def create_session(self, session: Session) -> None:
        """Create a new session."""
        file_path = self._get_session_file(session.session_id)
        with open(file_path, "w") as f:
            json.dump(session.to_dict(), f, indent=2)
        logger.debug(f"Created session file {file_path}")

    async def get_session(self, session_id: str) -> Optional[Session]:
        """Retrieve a session by ID."""
        file_path = self._get_session_file(session_id)
        if not file_path.exists():
            return None

        try:
            with open(file_path, "r") as f:
                data = json.load(f)

            session = Session(
                session_id=data["session_id"],
                fetch_id=data["fetch_id"],
                fetch_type=data["fetch_type"],
                status=data["status"],
                created_at=datetime.fromisoformat(data["created_at"]),
                last_checkpoint_at=(
                    datetime.fromisoformat(data["last_checkpoint_at"])
                    if data.get("last_checkpoint_at")
                    else None
                ),
                expires_at=(
                    datetime.fromisoformat(data["expires_at"])
                    if data.get("expires_at")
                    else None
                ),
                latitude=data.get("latitude"),
                longitude=data.get("longitude"),
                state_code=data.get("state_code"),
                partial_data=data.get("partial_data", {}),
                metadata=data.get("metadata", {}),
            )

            if session.is_expired():
                await self.delete_session(session_id)
                return None

            return session
        except Exception as e:
            logger.error(f"Error retrieving session {session_id}: {e}")
            return None

    async def update_session(self, session: Session) -> None:
        """Update an existing session."""
        file_path = self._get_session_file(session.session_id)
        with open(file_path, "w") as f:
            json.dump(session.to_dict(), f, indent=2)
        logger.debug(f"Updated session file {file_path}")

    async def delete_session(self, session_id: str) -> None:
        """Delete a session."""
        file_path = self._get_session_file(session_id)
        if file_path.exists():
            file_path.unlink()
            logger.debug(f"Deleted session file {file_path}")

    async def add_checkpoint(
        self, session_id: str, checkpoint: Checkpoint
    ) -> None:
        """Add a checkpoint to a session."""
        session = await self.get_session(session_id)
        if session:
            session.add_checkpoint(checkpoint)
            await self.update_session(session)
            logger.debug(
                f"Added checkpoint {checkpoint.checkpoint_number} to session {session_id}"
            )

    async def get_checkpoints(self, session_id: str) -> list[Checkpoint]:
        """Get all checkpoints for a session."""
        session = await self.get_session(session_id)
        return session.checkpoints if session else []

    async def cleanup_expired_sessions(self) -> int:
        """Remove expired sessions."""
        count = 0
        for file_path in self.storage_path.glob("*.json"):
            try:
                with open(file_path, "r") as f:
                    data = json.load(f)

                expires_at_str = data.get("expires_at")
                if expires_at_str:
                    expires_at = datetime.fromisoformat(expires_at_str)
                    if datetime.utcnow() > expires_at:
                        file_path.unlink()
                        count += 1
            except Exception as e:
                logger.error(f"Error checking session file {file_path}: {e}")

        if count > 0:
            logger.info(f"Cleaned up {count} expired sessions from file storage")
        return count


class SQLiteSessionStorage(SessionStorage):
    """SQLite database session storage backend."""

    def __init__(self, db_path: str = "./data/sessions.db"):
        """Initialize SQLite storage."""
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
        logger.info(f"Initialized SQLite session storage at {db_path}")

    def _init_db(self) -> None:
        """Initialize the database schema."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                # Create session_state table
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS session_state (
                        session_id TEXT PRIMARY KEY,
                        fetch_id TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'active',
                        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        last_checkpoint_at TIMESTAMP,
                        expires_at TIMESTAMP NOT NULL,
                        latitude REAL,
                        longitude REAL,
                        state_code TEXT,
                        fetch_type TEXT NOT NULL,
                        partial_data TEXT,
                        metadata TEXT,
                        UNIQUE(fetch_id)
                    )
                    """
                )

                # Create checkpoint_history table
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS checkpoint_history (
                        checkpoint_id TEXT PRIMARY KEY,
                        session_id TEXT NOT NULL,
                        checkpoint_number INTEGER NOT NULL,
                        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        checkpoint_data TEXT NOT NULL,
                        items_processed INTEGER DEFAULT 0,
                        total_items INTEGER,
                        status TEXT DEFAULT 'completed',
                        FOREIGN KEY (session_id) REFERENCES session_state(session_id) ON DELETE CASCADE
                    )
                    """
                )

                # Create indexes
                cursor.execute(
                    "CREATE INDEX IF NOT EXISTS idx_session_state_status ON session_state(status)"
                )
                cursor.execute(
                    "CREATE INDEX IF NOT EXISTS idx_session_state_expires_at ON session_state(expires_at)"
                )
                cursor.execute(
                    "CREATE INDEX IF NOT EXISTS idx_checkpoint_history_session_id ON checkpoint_history(session_id)"
                )

                conn.commit()
                logger.debug("Database schema initialized")
        except Exception as e:
            logger.error(f"Error initializing database: {e}")
            raise

    async def create_session(self, session: Session) -> None:
        """Create a new session."""
        try:
            # Ensure expires_at is set; if not, use a default timeout
            expires_at = session.expires_at
            if expires_at is None:
                expires_at = datetime.utcnow() + timedelta(seconds=3600)

            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO session_state
                    (session_id, fetch_id, status, created_at, expires_at, latitude, longitude, state_code, fetch_type, partial_data, metadata)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session.session_id,
                        session.fetch_id,
                        session.status,
                        session.created_at.isoformat(),
                        expires_at.isoformat(),
                        session.latitude,
                        session.longitude,
                        session.state_code,
                        session.fetch_type,
                        json.dumps(session.partial_data),
                        json.dumps(session.metadata),
                    ),
                )
                conn.commit()
                logger.debug(f"Created session {session.session_id} in database")
        except Exception as e:
            logger.error(f"Error creating session: {e}")
            raise

    async def get_session(self, session_id: str) -> Optional[Session]:
        """Retrieve a session by ID."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT * FROM session_state WHERE session_id = ?", (session_id,)
                )
                row = cursor.fetchone()

                if not row:
                    return None

                session = Session(
                    session_id=row["session_id"],
                    fetch_id=row["fetch_id"],
                    fetch_type=row["fetch_type"],
                    status=row["status"],
                    created_at=datetime.fromisoformat(row["created_at"]),
                    last_checkpoint_at=(
                        datetime.fromisoformat(row["last_checkpoint_at"])
                        if row["last_checkpoint_at"]
                        else None
                    ),
                    expires_at=(
                        datetime.fromisoformat(row["expires_at"])
                        if row["expires_at"]
                        else None
                    ),
                    latitude=row["latitude"],
                    longitude=row["longitude"],
                    state_code=row["state_code"],
                    partial_data=json.loads(row["partial_data"] or "{}"),
                    metadata=json.loads(row["metadata"] or "{}"),
                )

                if session.is_expired():
                    await self.delete_session(session_id)
                    return None

                # Load checkpoints
                cursor.execute(
                    "SELECT * FROM checkpoint_history WHERE session_id = ? ORDER BY checkpoint_number",
                    (session_id,),
                )
                for cp_row in cursor.fetchall():
                    checkpoint = Checkpoint(
                        checkpoint_id=cp_row["checkpoint_id"],
                        session_id=cp_row["session_id"],
                        checkpoint_number=cp_row["checkpoint_number"],
                        created_at=datetime.fromisoformat(cp_row["created_at"]),
                        checkpoint_data=json.loads(cp_row["checkpoint_data"]),
                        items_processed=cp_row["items_processed"],
                        total_items=cp_row["total_items"],
                        status=cp_row["status"],
                    )
                    session.add_checkpoint(checkpoint)

                return session
        except Exception as e:
            logger.error(f"Error retrieving session: {e}")
            return None

    async def update_session(self, session: Session) -> None:
        """Update an existing session."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    UPDATE session_state
                    SET status = ?, last_checkpoint_at = ?, expires_at = ?, latitude = ?, longitude = ?, state_code = ?, partial_data = ?, metadata = ?
                    WHERE session_id = ?
                    """,
                    (
                        session.status,
                        (
                            session.last_checkpoint_at.isoformat()
                            if session.last_checkpoint_at
                            else None
                        ),
                        session.expires_at.isoformat() if session.expires_at else None,
                        session.latitude,
                        session.longitude,
                        session.state_code,
                        json.dumps(session.partial_data),
                        json.dumps(session.metadata),
                        session.session_id,
                    ),
                )
                conn.commit()
                logger.debug(f"Updated session {session.session_id} in database")
        except Exception as e:
            logger.error(f"Error updating session: {e}")
            raise

    async def delete_session(self, session_id: str) -> None:
        """Delete a session."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM session_state WHERE session_id = ?", (session_id,))
                conn.commit()
                logger.debug(f"Deleted session {session_id} from database")
        except Exception as e:
            logger.error(f"Error deleting session: {e}")
            raise

    async def add_checkpoint(
        self, session_id: str, checkpoint: Checkpoint
    ) -> None:
        """Add a checkpoint to a session."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO checkpoint_history
                    (checkpoint_id, session_id, checkpoint_number, created_at, checkpoint_data, items_processed, total_items, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        checkpoint.checkpoint_id,
                        checkpoint.session_id,
                        checkpoint.checkpoint_number,
                        checkpoint.created_at.isoformat(),
                        json.dumps(checkpoint.checkpoint_data),
                        checkpoint.items_processed,
                        checkpoint.total_items,
                        checkpoint.status,
                    ),
                )

                # Update session's last_checkpoint_at
                cursor.execute(
                    "UPDATE session_state SET last_checkpoint_at = ? WHERE session_id = ?",
                    (checkpoint.created_at.isoformat(), session_id),
                )

                conn.commit()
                logger.debug(
                    f"Added checkpoint {checkpoint.checkpoint_number} to session {session_id}"
                )
        except Exception as e:
            logger.error(f"Error adding checkpoint: {e}")
            raise

    async def get_checkpoints(self, session_id: str) -> list[Checkpoint]:
        """Get all checkpoints for a session."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT * FROM checkpoint_history WHERE session_id = ? ORDER BY checkpoint_number",
                    (session_id,),
                )
                checkpoints = []
                for row in cursor.fetchall():
                    checkpoint = Checkpoint(
                        checkpoint_id=row["checkpoint_id"],
                        session_id=row["session_id"],
                        checkpoint_number=row["checkpoint_number"],
                        created_at=datetime.fromisoformat(row["created_at"]),
                        checkpoint_data=json.loads(row["checkpoint_data"]),
                        items_processed=row["items_processed"],
                        total_items=row["total_items"],
                        status=row["status"],
                    )
                    checkpoints.append(checkpoint)
                return checkpoints
        except Exception as e:
            logger.error(f"Error retrieving checkpoints: {e}")
            return []

    async def cleanup_expired_sessions(self) -> int:
        """Remove expired sessions."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "DELETE FROM session_state WHERE expires_at < ?",
                    (datetime.utcnow().isoformat(),),
                )
                count = cursor.rowcount
                conn.commit()
                if count > 0:
                    logger.info(f"Cleaned up {count} expired sessions from database")
                return count
        except Exception as e:
            logger.error(f"Error cleaning up expired sessions: {e}")
            return 0


class SessionManager:
    """Main session manager coordinating session lifecycle and storage."""

    def __init__(self, config_path: str = "./config/session_config.yaml"):
        """Initialize the session manager with configuration."""
        self.config = self._load_config(config_path)
        self.storage = self._init_storage()
        logger.info("Session manager initialized")

    def _load_config(self, config_path: str) -> dict[str, Any]:
        """Load configuration from YAML file."""
        try:
            with open(config_path, "r") as f:
                config = yaml.safe_load(f)
            logger.debug(f"Loaded configuration from {config_path}")
            return config
        except FileNotFoundError:
            logger.warning(f"Config file not found at {config_path}, using defaults")
            return self._get_default_config()
        except Exception as e:
            logger.error(f"Error loading config: {e}, using defaults")
            return self._get_default_config()

    def _get_default_config(self) -> dict[str, Any]:
        """Get default configuration."""
        return {
            "session_timeout": 3600,
            "max_retries": 3,
            "checkpoint_interval": 100,
            "storage_backend": "memory",
            "sqlite_db_path": "./data/sessions.db",
            "file_storage_path": "./data/sessions",
            "enable_logging": True,
            "log_level": "INFO",
        }

    def _init_storage(self) -> SessionStorage:
        """Initialize the storage backend based on configuration."""
        backend = self.config.get("storage_backend", "memory")

        if backend == "sqlite":
            db_path = self.config.get("sqlite_db_path", "./data/sessions.db")
            return SQLiteSessionStorage(db_path)
        elif backend == "file":
            file_path = self.config.get("file_storage_path", "./data/sessions")
            return FileSessionStorage(file_path)
        else:
            return InMemorySessionStorage()

    async def create_session(
        self,
        fetch_type: str,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        state_code: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> Session:
        """Create a new session for a fetch operation."""
        session_id = str(uuid.uuid4())
        fetch_id = str(uuid.uuid4())
        timeout = self.config.get("session_timeout", 3600)
        expires_at = datetime.utcnow() + timedelta(seconds=timeout)

        session = Session(
            session_id=session_id,
            fetch_id=fetch_id,
            fetch_type=fetch_type,
            status="active",
            created_at=datetime.utcnow(),
            expires_at=expires_at,
            latitude=latitude,
            longitude=longitude,
            state_code=state_code,
            metadata=metadata or {},
        )

        await self.storage.create_session(session)
        logger.info(f"Created new session {session_id} for {fetch_type}")
        return session

    async def get_session(self, session_id: str) -> Optional[Session]:
        """Retrieve a session by ID."""
        return await self.storage.get_session(session_id)

    async def update_session(self, session: Session) -> None:
        """Update a session."""
        await self.storage.update_session(session)

    async def delete_session(self, session_id: str) -> None:
        """Delete a session."""
        await self.storage.delete_session(session_id)
        logger.info(f"Deleted session {session_id}")

    async def create_checkpoint(
        self,
        session_id: str,
        checkpoint_data: dict[str, Any],
        items_processed: int = 0,
        total_items: Optional[int] = None,
    ) -> Optional[Checkpoint]:
        """Create a checkpoint for a session."""
        session = await self.get_session(session_id)
        if not session:
            logger.error(f"Session {session_id} not found")
            return None

        checkpoint_number = len(session.checkpoints) + 1
        checkpoint = Checkpoint(
            checkpoint_id=str(uuid.uuid4()),
            session_id=session_id,
            checkpoint_number=checkpoint_number,
            created_at=datetime.utcnow(),
            checkpoint_data=checkpoint_data,
            items_processed=items_processed,
            total_items=total_items,
            status="completed",
        )

        await self.storage.add_checkpoint(session_id, checkpoint)
        logger.debug(
            f"Created checkpoint {checkpoint_number} for session {session_id}"
        )
        return checkpoint

    async def get_session_progress(self, session_id: str) -> Optional[dict[str, Any]]:
        """Get progress information for a session."""
        session = await self.get_session(session_id)
        if not session:
            return None
        return session.get_progress()

    async def cancel_session(self, session_id: str) -> bool:
        """Cancel a session."""
        session = await self.get_session(session_id)
        if not session:
            return False

        session.status = "cancelled"
        await self.update_session(session)
        logger.info(f"Cancelled session {session_id}")
        return True

    async def cleanup_expired_sessions(self) -> int:
        """Clean up expired sessions."""
        return await self.storage.cleanup_expired_sessions()
