"""Request context: authenticated user + server-verified workspace membership."""

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import bind_workspace, get_session
from .errors import APIError
from .models import User, Workspace, WorkspaceMember
from .observability import workspace_var
from .security import decode_access_token

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def current_user(session: SessionDep, authorization: Annotated[str | None, Header()] = None) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise APIError(401, "unauthorized", "Missing bearer token")
    user_id = decode_access_token(authorization.split(" ", 1)[1].strip())
    user = await session.get(User, user_id) if user_id else None
    if user is None or user.status != "active":
        raise APIError(401, "unauthorized", "Invalid or expired token")
    return user


UserDep = Annotated[User, Depends(current_user)]


@dataclass(frozen=True)
class Context:
    user: User
    workspace: Workspace
    role: str


async def current_context(
    session: SessionDep,
    user: UserDep,
    x_workspace_id: Annotated[str | None, Header()] = None,
) -> Context:
    """Resolve the workspace. A client-supplied ID is only a hint: membership is always verified."""
    query = (
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id, Workspace.status == "active")
    )
    if x_workspace_id:
        try:
            ws_id = uuid.UUID(x_workspace_id)
        except ValueError as exc:
            raise APIError(403, "forbidden_workspace", "Not a member of this workspace") from exc
        query = query.where(Workspace.id == ws_id)
    else:
        query = query.where(Workspace.type == "personal")
    row = (await session.execute(query.limit(1))).first()
    if row is None:
        raise APIError(403, "forbidden_workspace", "Not a member of this workspace")
    await bind_workspace(session, row[0].id)
    workspace_var.set(str(row[0].id))
    return Context(user=user, workspace=row[0], role=row[1])


ContextDep = Annotated[Context, Depends(current_context)]


def require_role(ctx: Context, *roles: str) -> None:
    """Server-side role check. Roles come from the verified membership row, never from the client."""
    if ctx.role not in roles:
        raise APIError(403, "forbidden_role", "Your role in this workspace does not allow this action")
