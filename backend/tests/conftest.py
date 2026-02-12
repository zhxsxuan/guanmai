"""Test fixtures and configuration."""

import pytest


@pytest.fixture
def sample_task_data() -> dict[str, str]:
    """Sample task creation data for testing."""
    return {
        "source_event_id": "550e8400-e29b-41d4-a716-446655440000",
        "group_id": "group_001",
        "user_id": "user_001",
        "message_type": "text",
        "raw_text": "明天送50斤土豆，20斤白菜",
    }
