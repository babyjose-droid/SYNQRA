import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class SignupIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    display_name: str = Field(min_length=1, max_length=120)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    workspace_id: uuid.UUID


class WorkspaceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    type: str
    plan_id: str
    role: str


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    is_platform_admin: bool = False
    workspaces: list[WorkspaceOut]


class ModelOut(BaseModel):
    id: str
    provider: str
    display_name: str
    context_tokens: int
    price_input: int
    price_output: int


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=32_000)
    conversation_id: uuid.UUID | None = None
    mode: Literal["simple", "expert"] = "simple"
    model_preference: str | None = Field(default=None, max_length=120)
    knowledge_base_ids: list[uuid.UUID] | None = Field(default=None, max_length=10)
    file_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    mode: str
    created_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    role: str
    content: str
    provider: str | None
    model_id: str | None
    input_tokens: int
    output_tokens: int
    created_at: datetime


class UsageEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    provider: str
    model_id: str
    intent: str
    input_tokens: int
    output_tokens: int
    credits: int
    latency_ms: int
    outcome: str
    created_at: datetime


class LedgerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    event_type: str
    credits_delta: int
    balance_after: int
    reference_id: str | None
    created_at: datetime


class UsageOut(BaseModel):
    workspace_id: uuid.UUID
    plan_id: str
    balance: int
    events: list[UsageEventOut]
    ledger: list[LedgerOut]


class KnowledgeBaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    visibility: str
    embedding_model: str
    created_at: datetime


class FileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    knowledge_base_id: uuid.UUID
    filename: str
    mime_type: str
    size_bytes: int
    status: str
    scan_status: str
    error: str | None
    page_count: int
    chunk_count: int
    created_at: datetime


class Citation(BaseModel):
    n: int
    file_id: uuid.UUID
    filename: str
    location: str
