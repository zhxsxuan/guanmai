"""Unit tests for Pydantic schemas and basic model validation."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.task import (
    AIParseResult,
    HumanEditItem,
    HumanEditResult,
    ParsedItem,
    TaskConfirm,
    TaskCreate,
    TaskStatusEnum,
    TaskUpdate,
)


class TestParsedItem:
    """Tests for ParsedItem schema."""

    def test_valid_item(self) -> None:
        item = ParsedItem(
            raw_name="土豆",
            quantity=50.0,
            unit="斤",
            suggest_sku_id="sku_001",
            confidence=0.85,
        )
        assert item.raw_name == "土豆"
        assert item.confidence == 0.85

    def test_confidence_range(self) -> None:
        with pytest.raises(ValidationError):
            ParsedItem(raw_name="test", confidence=1.5)

    def test_minimal_item(self) -> None:
        item = ParsedItem(raw_name="青菜")
        assert item.quantity is None
        assert item.confidence == 0.0


class TestAIParseResult:
    """Tests for AIParseResult schema."""

    def test_empty_result(self) -> None:
        result = AIParseResult()
        assert result.items == []
        assert result.raw_text == ""

    def test_with_items(self) -> None:
        result = AIParseResult(
            items=[
                ParsedItem(raw_name="土豆", quantity=50, unit="斤", confidence=0.9),
                ParsedItem(raw_name="白菜", quantity=20, unit="斤", confidence=0.85),
            ],
            raw_text="明天送50斤土豆，20斤白菜",
        )
        assert len(result.items) == 2


class TestTaskCreate:
    """Tests for TaskCreate schema."""

    def test_valid_create(self) -> None:
        data = TaskCreate(
            source_event_id=uuid4(),
            group_id="group_001",
            user_id="user_001",
            message_type="text",
            raw_text="50斤土豆",
        )
        assert data.message_type == "text"

    def test_invalid_message_type(self) -> None:
        with pytest.raises(ValidationError):
            TaskCreate(
                source_event_id=uuid4(),
                group_id="group_001",
                user_id="user_001",
                message_type="video",
            )

    def test_empty_group_id(self) -> None:
        with pytest.raises(ValidationError):
            TaskCreate(
                source_event_id=uuid4(),
                group_id="",
                user_id="user_001",
                message_type="text",
            )


class TestTaskUpdate:
    """Tests for TaskUpdate schema."""

    def test_update_status(self) -> None:
        update = TaskUpdate(status=TaskStatusEnum.REVIEWING)
        assert update.status == TaskStatusEnum.REVIEWING

    def test_update_human_result(self) -> None:
        update = TaskUpdate(
            human_result=HumanEditResult(
                items=[
                    HumanEditItem(
                        sku_id="sku_001",
                        sku_name="土豆(大)",
                        quantity=50,
                        unit="斤",
                    )
                ]
            )
        )
        assert len(update.human_result.items) == 1


class TestTaskConfirm:
    """Tests for TaskConfirm schema."""

    def test_valid_confirm(self) -> None:
        confirm = TaskConfirm(
            human_result=HumanEditResult(
                items=[
                    HumanEditItem(
                        sku_id="sku_001",
                        sku_name="土豆(大)",
                        quantity=60,
                        unit="斤",
                    )
                ]
            )
        )
        assert confirm.human_result.items[0].quantity == 60

    def test_invalid_quantity(self) -> None:
        with pytest.raises(ValidationError):
            TaskConfirm(
                human_result=HumanEditResult(
                    items=[
                        HumanEditItem(
                            sku_id="sku_001",
                            sku_name="土豆",
                            quantity=-1,
                            unit="斤",
                        )
                    ]
                )
            )
