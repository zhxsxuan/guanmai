"""Prompt template management API: CRUD and live testing."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.database import get_db
from app.models.merchant import GroupBinding, User
from app.models.prompt_template import PromptTemplate, PromptType
from app.schemas.prompt import (
    PromptTemplateCreate,
    PromptTemplateResponse,
    PromptTemplateUpdate,
    PromptTestRequest,
    PromptTestResponse,
)

router = APIRouter(prefix="/prompts", tags=["Prompt 管理"])


# ── Helpers ──────────────────────────────────────────────────────────


async def _get_template_or_404(
    db: AsyncSession, template_id: UUID, merchant_id: UUID
) -> PromptTemplate:
    result = await db.execute(
        select(PromptTemplate).where(
            PromptTemplate.id == template_id,
            PromptTemplate.merchant_id == merchant_id,
        )
    )
    tpl = result.scalar_one_or_none()
    if tpl is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="模板不存在")
    return tpl


async def _enrich_response(
    db: AsyncSession, tpl: PromptTemplate
) -> PromptTemplateResponse:
    """Build response with group name if bound."""
    group_name: str | None = None
    if tpl.group_binding_id:
        grp_result = await db.execute(
            select(GroupBinding.wx_group_name).where(GroupBinding.id == tpl.group_binding_id)
        )
        group_name = grp_result.scalar_one_or_none()

    return PromptTemplateResponse(
        id=tpl.id,
        merchant_id=tpl.merchant_id,
        group_binding_id=tpl.group_binding_id,
        name=tpl.name,
        prompt_type=tpl.prompt_type.value,
        content=tpl.content,
        is_active=tpl.is_active,
        created_at=tpl.created_at,
        updated_at=tpl.updated_at,
        group_name=group_name,
    )


# ── CRUD ─────────────────────────────────────────────────────────────


@router.get("", response_model=list[PromptTemplateResponse])
async def list_prompt_templates(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PromptTemplateResponse]:
    """List all prompt templates for the current merchant."""
    result = await db.execute(
        select(PromptTemplate)
        .where(PromptTemplate.merchant_id == current_user.merchant_id)
        .order_by(PromptTemplate.created_at.desc())
    )
    templates = result.scalars().all()
    return [await _enrich_response(db, t) for t in templates]


@router.post("", response_model=PromptTemplateResponse, status_code=status.HTTP_201_CREATED)
async def create_prompt_template(
    data: PromptTemplateCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PromptTemplateResponse:
    """Create a new prompt template."""
    # Validate prompt_type
    try:
        pt = PromptType(data.prompt_type)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"无效的模板类型: {data.prompt_type}, 可选: parsing, agent",
        )

    # Validate group_binding_id belongs to this merchant
    if data.group_binding_id:
        grp = await db.execute(
            select(GroupBinding).where(
                GroupBinding.id == data.group_binding_id,
                GroupBinding.merchant_id == current_user.merchant_id,
            )
        )
        if grp.scalar_one_or_none() is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="指定的微信群绑定不存在",
            )

    tpl = PromptTemplate(
        merchant_id=current_user.merchant_id,
        group_binding_id=data.group_binding_id,
        name=data.name,
        prompt_type=pt,
        content=data.content,
        is_active=data.is_active,
    )
    db.add(tpl)
    await db.flush()
    await db.refresh(tpl)
    return await _enrich_response(db, tpl)


@router.put("/{template_id}", response_model=PromptTemplateResponse)
async def update_prompt_template(
    template_id: UUID,
    data: PromptTemplateUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PromptTemplateResponse:
    """Update an existing prompt template."""
    tpl = await _get_template_or_404(db, template_id, current_user.merchant_id)

    if data.name is not None:
        tpl.name = data.name
    if data.content is not None:
        tpl.content = data.content
    if data.is_active is not None:
        tpl.is_active = data.is_active
    if data.group_binding_id is not None:
        tpl.group_binding_id = data.group_binding_id

    await db.flush()
    await db.refresh(tpl)
    return await _enrich_response(db, tpl)


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_prompt_template(
    template_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete a prompt template."""
    tpl = await _get_template_or_404(db, template_id, current_user.merchant_id)
    await db.delete(tpl)
    await db.flush()


# ── Live test ────────────────────────────────────────────────────────


@router.post("/test", response_model=PromptTestResponse)
async def test_prompt(
    data: PromptTestRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PromptTestResponse:
    """Test a prompt by sending text to the LLM with the custom prompt appended."""
    from app.services.ai_service import _call_llm, SYSTEM_PROMPT, MULTI_GROUP_PROMPT

    # Build the full prompt with the custom addition
    full_prompt = SYSTEM_PROMPT + "\n\n" + MULTI_GROUP_PROMPT
    if data.prompt_content.strip():
        full_prompt += f"\n\n# 客户专属补充规则\n{data.prompt_content}"

    # Call LLM with custom prompt override
    result = await _call_llm(
        text=data.test_text,
        custom_prompt=full_prompt,
    )

    # Truncate prompt for display (first 500 chars)
    prompt_preview = full_prompt[:500] + ("..." if len(full_prompt) > 500 else "")

    return PromptTestResponse(result=result, prompt_used=prompt_preview)
