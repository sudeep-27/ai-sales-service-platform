from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.deps import RateLimiterDep, SessionDep
from app.assistant import service
from app.assistant.schemas import (
    ActionRead,
    AssistantStatus,
    ConversationDetail,
    ConversationRead,
    Exchange,
    MessageCreate,
)
from app.assistant.service import Assistant
from app.identity.dependencies import require
from app.identity.principal import Principal

router = APIRouter(prefix="/assistant", tags=["assistant"])

AssistantUser = Annotated[Principal, Depends(require("assistant:use"))]


def get_assistant(request: Request) -> Assistant:
    assistant: Assistant = request.app.state.assistant
    return assistant


AssistantDep = Annotated[Assistant, Depends(get_assistant)]


@router.get("/status", response_model=AssistantStatus)
async def assistant_status(
    principal: AssistantUser, session: SessionDep, assistant: AssistantDep
) -> AssistantStatus:
    """Whether answers come from the AI model (`ai`) or from search only (`search`, with the
    reason), and which tools this user's assistant may use."""
    return await service.status(session, assistant, principal)


@router.get("/conversations", response_model=list[ConversationRead])
async def list_conversations(
    principal: AssistantUser, session: SessionDep
) -> list[ConversationRead]:
    """The user's own conversations, newest first (nobody else's, admins included)."""
    return await service.list_conversations(session, principal)


@router.post("/conversations", response_model=Exchange, status_code=status.HTTP_201_CREATED)
async def start_conversation(
    payload: MessageCreate,
    principal: AssistantUser,
    session: SessionDep,
    assistant: AssistantDep,
    limiter: RateLimiterDep,
) -> Exchange:
    """Start a conversation with a first message; returns the assistant's reply."""
    return await service.send(session, assistant, limiter, principal, None, payload.content)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: uuid.UUID, principal: AssistantUser, session: SessionDep
) -> ConversationDetail:
    return await service.get_conversation(session, principal, conversation_id)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=Exchange,
    status_code=status.HTTP_201_CREATED,
)
async def send_message(
    conversation_id: uuid.UUID,
    payload: MessageCreate,
    principal: AssistantUser,
    session: SessionDep,
    assistant: AssistantDep,
    limiter: RateLimiterDep,
) -> Exchange:
    """Ask a follow-up. Product cards, prices and sources in the reply come from the
    catalogue and approved documents; the model's text is checked before it is shown."""
    return await service.send(
        session, assistant, limiter, principal, conversation_id, payload.content
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID, principal: AssistantUser, session: SessionDep
) -> Response:
    """Delete a conversation and its messages. A confirmed enquiry's lead is kept."""
    await service.delete_conversation(session, principal, conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/actions/{action_id}/confirm", response_model=ActionRead)
async def confirm_action(
    action_id: uuid.UUID, principal: AssistantUser, session: SessionDep
) -> ActionRead:
    """Send an enquiry the assistant prepared (customers, their own, before it expires)."""
    return await service.confirm_action(session, principal, action_id)


@router.post("/actions/{action_id}/cancel", response_model=ActionRead)
async def cancel_action(
    action_id: uuid.UUID, principal: AssistantUser, session: SessionDep
) -> ActionRead:
    return await service.cancel_action(session, principal, action_id)
