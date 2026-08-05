# Global Weather MCP Server

A [Model Context Protocol (MCP)](https://modelcontextprotocol.io) server that gives AI assistants access to weather data without API keys.

- US weather alerts from the [National Weather Service API](https://api.weather.gov)
- US point forecasts from the National Weather Service
- Global 5-day forecasts from [Open-Meteo](https://open-meteo.com), including India
- **NEW**: Continue/Resume feature for interrupted weather fetch operations

## Requirements

| Requirement | Version |
| --- | --- |
| Python | 3.14+ |
| uv | Latest |
| Claude Desktop or another MCP client | Latest |

Check your local versions:

```bash
python --version
uv --version
```

## Installation

```bash
git clone https://github.com/YOUR-USERNAME/global-weather-mcp-server.git
cd global-weather-mcp-server
uv sync
```

No API keys are required.

## Connect to Claude Desktop on Windows

For the Microsoft Store/package install of Claude Desktop, open this config file:

```text
%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Roaming\Claude\claude_desktop_config.json
```

Add only this server entry inside the `mcpServers` object:

```json
{
  "mcpServers": {
    "global-weather": {
      "command": "uv",
      "args": [
        "--directory",
        "C:\\path\\to\\weather-mcp",
        "run",
        "global_weather_mcp_server.py"
      ]
    }
  }
}
```

If the config file already has other MCP servers, keep them and add only the `global-weather` block. Restart Claude Desktop after saving the file.

## Tools

### Original Weather Tools (Backward Compatible)

#### `get_alerts`

Get active weather alerts for a US state.

Example:

```text
What are the active weather alerts in California?
```

#### `get_forecast`

Get a detailed National Weather Service forecast for a US location by latitude and longitude.

Example:

```text
What's the weather forecast for latitude 40.71, longitude -74.01?
```

#### `get_forecast_global`

Get current conditions and a 5-day forecast for any location worldwide by latitude and longitude.

Examples:

```text
What's the weather forecast for latitude 19.0760, longitude 72.8777?
Get the weather for latitude 28.6139, longitude 77.2090.
```

Useful Indian city coordinates:

| City | Latitude | Longitude |
| --- | --- | --- |
| New Delhi | 28.6139 | 77.2090 |
| Mumbai | 19.0760 | 72.8777 |
| Bangalore | 12.9716 | 77.5946 |
| Chennai | 13.0827 | 80.2707 |
| Kolkata | 22.5726 | 88.3639 |
| Hyderabad | 17.3850 | 78.4867 |
| Pune | 18.5204 | 73.8567 |

### Continue/Resume Tools (NEW)

The server now supports session-based weather fetching with checkpoint and resumption capabilities. This allows interrupted operations to be resumed from their last checkpoint without starting over.

#### `weather_fetch_alerts_with_session`

Get weather alerts with session tracking for resumption capability.

**Args:**
- `state`: Two-letter US state code (e.g., CA, NY)

**Returns:** JSON with alerts and session_id

**Example:**

```json
{
  "success": true,
  "alerts": "Event: Severe Thunderstorm Warning\nArea: San Francisco Bay Area\n...",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "completed"
}
```

#### `weather_fetch_forecast_with_session`

Get NWS forecast with session tracking.

**Args:**
- `latitude`: Latitude of the location
- `longitude`: Longitude of the location

**Returns:** JSON with forecast and session_id

#### `weather_fetch_global_with_session`

Get global forecast with session tracking.

**Args:**
- `latitude`: Latitude of the location
- `longitude`: Longitude of the location

**Returns:** JSON with forecast and session_id

#### `weather_fetch_continue`

Resume a previously interrupted weather fetch operation.

**Args:**
- `session_id`: The session ID from a previous fetch operation

**Returns:** JSON with resumed results and updated session status

**Example:**

```json
{
  "success": true,
  "result": "Event: Severe Thunderstorm Warning\n...",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "completed",
  "progress": {
    "session_id": "550e8400-e29b-41d4-a716-446655440000",
    "status": "completed",
    "checkpoints_created": 3,
    "items_processed": 150,
    "total_items": 150
  }
}
```

#### `weather_session_status`

Get the status and progress of a weather fetch session.

**Args:**
- `session_id`: The session ID to check

**Returns:** JSON with session progress information

**Example:**

```json
{
  "success": true,
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "progress": {
    "session_id": "550e8400-e29b-41d4-a716-446655440000",
    "status": "active",
    "checkpoints_created": 2,
    "last_checkpoint_number": 2,
    "items_processed": 100,
    "total_items": 500,
    "created_at": "2024-01-15T10:30:00",
    "last_checkpoint_at": "2024-01-15T10:30:45",
    "expires_at": "2024-01-15T11:30:00"
  }
}
```

#### `weather_session_cancel`

Cancel an active weather fetch session.

**Args:**
- `session_id`: The session ID to cancel

**Returns:** JSON with cancellation status

#### `weather_cleanup_expired_sessions`

Clean up expired sessions from storage (maintenance tool).

**Returns:** JSON with cleanup statistics

## Continue/Resume Feature

### Overview

The continue/resume feature allows weather fetch operations to be interrupted and resumed from their last checkpoint. This is useful for:

- **Network interruptions**: Resume after temporary network failures
- **Timeout handling**: Continue after operation timeouts
- **Large data fetches**: Resume pagination from the last completed batch
- **User cancellation**: Pause and resume operations at will

### How It Works

1. **Session Creation**: When you call a `weather_fetch_*_with_session` tool, a session is created with a unique `session_id`
2. **Checkpointing**: As data is fetched, checkpoints are automatically created at regular intervals
3. **Interruption**: If the operation is interrupted (network error, timeout, etc.), the session state is preserved
4. **Resumption**: Call `weather_fetch_continue` with the `session_id` to resume from the last checkpoint
5. **Progress Tracking**: Use `weather_session_status` to monitor progress at any time

### Configuration

Session behavior is controlled by `config/session_config.yaml`:

```yaml
# Session timeout in seconds (default: 1 hour)
session_timeout: 3600

# Maximum number of retries for failed operations
max_retries: 3

# Checkpoint interval - create checkpoint after processing N items
checkpoint_interval: 100

# Storage backend: 'memory', 'file', or 'sqlite'
storage_backend: 'sqlite'

# SQLite database path (used when storage_backend is 'sqlite')
sqlite_db_path: './data/sessions.db'

# Retry policy configuration
retry_policy:
  initial_backoff: 1
  max_backoff: 60
  backoff_multiplier: 2
  jitter_factor: 0.1
```

### Storage Backends

The session manager supports three storage backends:

#### In-Memory Storage (Default)
- Fastest performance
- Sessions lost on server restart
- Suitable for development and testing

```yaml
storage_backend: 'memory'
```

#### File-Based Storage
- Sessions persisted to JSON files
- Survives server restarts
- Suitable for single-server deployments

```yaml
storage_backend: 'file'
file_storage_path: './data/sessions'
```

#### SQLite Storage
- Persistent database storage
- Efficient querying and cleanup
- Suitable for production deployments

```yaml
storage_backend: 'sqlite'
sqlite_db_path: './data/sessions.db'
```

### Usage Examples

#### Example 1: Basic Weather Fetch with Session

```python
# Fetch alerts with session tracking
response = await weather_fetch_alerts_with_session("CA")
session_id = response["session_id"]

# If interrupted, resume later
if not response["success"]:
    # Resume the operation
    resume_response = await weather_fetch_continue(session_id)
```

#### Example 2: Monitor Progress

```python
# Start a fetch
response = await weather_fetch_global_with_session(28.6139, 77.2090)
session_id = response["session_id"]

# Check progress
progress = await weather_session_status(session_id)
print(f"Progress: {progress['progress']['items_processed']}/{progress['progress']['total_items']}")

# If needed, resume
if progress['progress']['status'] != 'completed':
    await weather_fetch_continue(session_id)
```

#### Example 3: Cancel and Cleanup

```python
# Start a long-running fetch
response = await weather_fetch_alerts_with_session("TX")
session_id = response["session_id"]

# Cancel if needed
await weather_session_cancel(session_id)

# Cleanup expired sessions
cleanup_result = await weather_cleanup_expired_sessions()
print(f"Removed {cleanup_result['expired_sessions_removed']} expired sessions")
```

### Session Management Best Practices

1. **Store Session IDs**: Always store the `session_id` returned from fetch operations for potential resumption
2. **Monitor Progress**: Use `weather_session_status` to track long-running operations
3. **Handle Timeouts**: Implement timeout handling with resumption logic
4. **Cleanup**: Periodically call `weather_cleanup_expired_sessions` to free up storage
5. **Error Handling**: Distinguish between recoverable errors (network) and fatal errors (invalid input)

### Error Handling

The system automatically classifies errors:

- **Recoverable Errors** (network failures, timeouts): Operations can be resumed
- **Transient Errors** (rate limiting): Operations retry with exponential backoff
- **Fatal Errors** (invalid input, 404): Operations cannot be resumed

### Logging and Monitoring

Enable detailed logging in `config/session_config.yaml`:

```yaml
enable_logging: true
log_level: 'DEBUG'  # DEBUG, INFO, WARNING, ERROR
```

Logs include:
- Session creation and lifecycle events
- Checkpoint creation and resumption
- Error classification and retry attempts
- Storage backend operations

## Test Locally

### Run the Original Server

```bash
uv run global_weather_mcp_server.py
```

### Run the Extended Server with Continue/Resume

```bash
uv run global_weather_mcp_server_extended.py
```

### Run Tests

```bash
# Install test dependencies
uv sync --extra test

# Run all tests
uv run pytest tests/ -v

# Run specific test file
uv run pytest tests/test_session_resumption.py -v

# Run with coverage
uv run pytest tests/ --cov=src --cov-report=html
```

## Project Structure

```text
global-weather-mcp-server/
|-- global_weather_mcp_server.py          # Original server (backward compatible)
|-- global_weather_mcp_server_extended.py # Extended server with continue/resume
|-- pyproject.toml
|-- uv.lock
|-- README.md
|-- .gitignore
|-- src/
|   |-- __init__.py
|   |-- session_manager.py                # Session lifecycle and storage
|   |-- weather_fetch_handler.py          # Weather fetch with checkpointing
|   `-- error_recovery.py                 # Error handling and retry logic
|-- config/
|   `-- session_config.yaml               # Session configuration
|-- schema/
|   `-- session_schema.sql                # Database schema
`-- tests/
    |-- __init__.py
    |-- test_session_resumption.py        # Session and checkpoint tests
    `-- test_mcp_continue_protocol.py     # MCP protocol integration tests
```

## Architecture

### Session State Infrastructure

The session manager tracks:
- Session lifecycle (active, paused, completed, failed, expired)
- Fetch progress and checkpoints
- Partial data accumulation
- Session metadata and configuration

### Weather Fetch Handler

Refactored to support:
- Checkpoint creation at logical intervals
- Resumption from last checkpoint
- Partial data handling
- Error recovery with retry logic

### Error Recovery

Intelligent error handling:
- Error classification (recoverable vs. fatal)
- Exponential backoff with jitter
- Retry policy configuration
- Resumption decision engine

### Storage Backends

Pluggable storage:
- In-memory (development)
- File-based (single-server)
- SQLite (production)

## Contributing

Contributions are welcome! Please ensure:
- All tests pass: `uv run pytest tests/ -v`
- Code follows project style
- New features include tests and documentation

## License

MIT License - See LICENSE file for details
