from fastapi import APIRouter
from sqlalchemy import func, select

from ..analytics import track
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
    track(session, "signup", ws.id, user.id)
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
    return MeOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_platform_admin=user.is_platform_admin,
        workspaces=await _workspaces(session, user),
    )


@router.get("/workspaces", response_model=list[WorkspaceOut])
async def workspaces(session: SessionDep, user: UserDep) -> list[WorkspaceOut]:
    return await _workspaces(session, user)


@router.get("/me/export")
async def export_my_data(session: SessionDep, user: UserDep) -> dict[str, object]:
    """Data portability: the user's profile and the content of their personal workspace."""
    from ..models import Conversation, File, Message, Task, UsageEvent

    ws_ids = [w.id for w in await _workspaces(session, user) if w.type == "personal"]
    convs = (await session.scalars(select(Conversation).where(Conversation.workspace_id.in_(ws_ids)))).all()
    msgs = (
        await session.scalars(select(Message).where(Message.workspace_id.in_(ws_ids)).order_by(Message.created_at))
    ).all()
    files = (await session.scalars(select(File).where(File.workspace_id.in_(ws_ids)))).all()
    tasks = (await session.scalars(select(Task).where(Task.workspace_id.in_(ws_ids)))).all()
    usage = (await session.scalars(select(UsageEvent).where(UsageEvent.user_id == user.id))).all()
    return {
        "user": {"id": user.id, "email": user.email, "display_name": user.display_name, "created_at": user.created_at},
        "conversations": [
            {
                "id": c.id,
                "title": c.title,
                "created_at": c.created_at,
                "messages": [
                    {"role": m.role, "content": m.content, "model_id": m.model_id, "created_at": m.created_at}
                    for m in msgs
                    if m.conversation_id == c.id
                ],
            }
            for c in convs
        ],
        "files": [{"filename": f.filename, "status": f.status, "created_at": f.created_at} for f in files],
        "tasks": [{"title": t.title, "type": t.task_type, "status": t.status, "output": t.output_json} for t in tasks],
        "usage": [{"model_id": u.model_id, "credits": u.credits, "created_at": u.created_at} for u in usage],
    }


class DeleteIn(LoginIn):
    confirm: str


@router.post("/me/delete")
async def delete_my_account(body: DeleteIn, session: SessionDep, user: UserDep) -> dict[str, str]:
    """Erase the account: personal workspace content and stored objects are deleted; the user is anonymised.
    Billing and usage records are retained (without content) where law requires."""
    from sqlalchemy import delete as sql_delete

    from ..models import Asset, Conversation, DocumentChunk, File, KnowledgeBase, Message, Task
    from ..storage import get_storage

    if (
        body.confirm != "DELETE"
        or body.email.lower() != user.email
        or not verify_password(body.password, user.password_hash)
    ):
        raise APIError(400, "confirmation_failed", "Type DELETE and re-enter your email and password to confirm")
    memberships = (await session.scalars(select(WorkspaceMember).where(WorkspaceMember.user_id == user.id))).all()
    for m in memberships:
        ws = await session.get(Workspace, m.workspace_id)
        assert ws is not None
        if ws.type != "personal" and m.role == "owner":
            owners = await session.scalar(
                select(func.count())
                .select_from(WorkspaceMember)
                .where(WorkspaceMember.workspace_id == ws.id, WorkspaceMember.role == "owner")
            )
            if (owners or 0) <= 1:
                raise APIError(409, "last_owner", f"Transfer ownership of '{ws.name}' before deleting your account")
    storage = get_storage()
    for m in memberships:
        ws = await session.get(Workspace, m.workspace_id)
        assert ws is not None
        if ws.type == "personal":
            for f in (await session.scalars(select(File).where(File.workspace_id == ws.id))).all():
                await storage.delete(f.storage_key)
            for a in (await session.scalars(select(Asset).where(Asset.workspace_id == ws.id))).all():
                await storage.delete(a.storage_key)
            for t in (await session.scalars(select(Task).where(Task.workspace_id == ws.id))).all():
                for art in t.output_json.get("artifacts", []):
                    await storage.delete(art["key"])
                await session.delete(t)
            await session.execute(sql_delete(DocumentChunk).where(DocumentChunk.workspace_id == ws.id))
            await session.execute(sql_delete(Message).where(Message.workspace_id == ws.id))
            await session.execute(sql_delete(Asset).where(Asset.workspace_id == ws.id))
            for f in (await session.scalars(select(File).where(File.workspace_id == ws.id))).all():
                f.status, f.filename = "deleted", "deleted"
            for c in (await session.scalars(select(Conversation).where(Conversation.workspace_id == ws.id))).all():
                c.title = "deleted"
            for kb in (await session.scalars(select(KnowledgeBase).where(KnowledgeBase.workspace_id == ws.id))).all():
                kb.status = "deleted"
            ws.status, ws.name = "deleted", "deleted"
        await session.delete(m)
    user.email = f"deleted-{user.id}@deleted.invalid"
    user.display_name, user.status, user.password_hash = "Deleted user", "deleted", "!"
    session.add(
        AuditLog(
            workspace_id=None,
            actor_id=user.id,
            action="user.delete",
            resource_type="user",
            resource_id=str(user.id),
            metadata_json={},
        )
    )
    await session.commit()
    return {"status": "deleted"}
