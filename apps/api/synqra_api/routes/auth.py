from fastapi import APIRouter
from sqlalchemy import func, select

from ..billing import post_ledger
from ..config import get_settings
from ..deps import SessionDep, UserDep
from ..errors import APIError
from ..models import AuditLog, TenantSettings, User, Workspace, WorkspaceMember
from ..schemas import LoginIn, MeOut, SignupIn, TokenOut, WorkspaceOut
from ..security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/v1", tags=["auth"])
_DUMMY_HASH = hash_password("timing-equaliser-not-a-real-password")


@router.post("/auth/signup", response_model=TokenOut, status_code=201)
async def signup(body: SignupIn, session: SessionDep) -> TokenOut:
    email = body.email.lower()
    if await session.scalar(select(func.count()).select_from(User).where(User.email == email)):
        raise APIError(409, "email_taken", "An account with this email already exists")
    user = User(email=email, password_hash=hash_password(body.password), display_name=body.display_name.strip())
    session.add(user)
    await session.flush()
    ws = Workspace(name=f"{user.display_name}'s workspace", type="personal", owner_user_id=user.id, plan_id="free")
    session.add(ws)
    await session.flush()
    session.add_all(
        [
            WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="owner"),
            TenantSettings(workspace_id=ws.id, policy={}),
            AuditLog(
                workspace_id=ws.id,
                actor_id=user.id,
                action="user.signup",
                resource_type="user",
                resource_id=str(user.id),
                metadata_json={},
            ),
        ]
    )
    await post_ledger(session, ws.id, "grant", get_settings().free_plan_credits, reference_id="plan:free")
    await session.commit()
    return TokenOut(access_token=create_access_token(user.id), workspace_id=ws.id)


@router.post("/auth/login", response_model=TokenOut)
async def login(body: LoginIn, session: SessionDep) -> TokenOut:
    user = await session.scalar(select(User).where(User.email == body.email.lower()))
    if user is None:
        verify_password(body.password, _DUMMY_HASH)  # constant-ish timing
        raise APIError(401, "invalid_credentials", "Email or password is incorrect")
    if not verify_password(body.password, user.password_hash) or user.status != "active":
        raise APIError(401, "invalid_credentials", "Email or password is incorrect")
    ws_id = await session.scalar(
        select(Workspace.id)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id, Workspace.type == "personal")
    )
    session.add(
        AuditLog(
            workspace_id=ws_id,
            actor_id=user.id,
            action="user.login",
            resource_type="user",
            resource_id=str(user.id),
            metadata_json={},
        )
    )
    await session.commit()
    assert ws_id is not None
    return TokenOut(access_token=create_access_token(user.id), workspace_id=ws_id)


async def _workspaces(session: SessionDep, user: UserDep) -> list[WorkspaceOut]:
    rows = await session.execute(
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id)
        .order_by(Workspace.created_at)
    )
    return [WorkspaceOut(id=w.id, name=w.name, type=w.type, plan_id=w.plan_id, role=r) for w, r in rows.all()]


@router.get("/me", response_model=MeOut)
async def me(session: SessionDep, user: UserDep) -> MeOut:
    return MeOut(id=user.id, email=user.email, display_name=user.display_name, workspaces=await _workspaces(session, user))


@router.get("/workspaces", response_model=list[WorkspaceOut])
async def workspaces(session: SessionDep, user: UserDep) -> list[WorkspaceOut]:
    return await _workspaces(session, user)
