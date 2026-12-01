"""Allow-listed agent tools. Tools with external side effects are ACTIONS and always need approval."""

import ast
import operator
import re
from typing import Any

from ..errors import APIError

ACTIONS = {"send_email", "post_message"}
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-zA-Z]{2,}$")
_CHANNEL = re.compile(r"^#?[a-z0-9_-]{1,80}$")


def validate_params(action: str, params: dict[str, Any]) -> dict[str, Any]:
    """Server-side validation of action parameters (including edits made at approval time)."""
    if action == "send_email":
        to = str(params.get("to", "")).strip()
        subject = str(params.get("subject", "")).strip()[:200]
        body = str(params.get("body", ""))[:20000]
        if not _EMAIL.match(to):
            raise APIError(422, "invalid_parameters", "A valid recipient email is required")
        return {"to": to, "subject": subject or "Proposal", "body": body}
    if action == "post_message":
        channel = str(params.get("channel", "")).strip().lower()
        text = str(params.get("text", ""))[:4000]
        if not _CHANNEL.match(channel):
            raise APIError(422, "invalid_parameters", "A valid channel name is required, e.g. #strategy")
        return {"channel": channel if channel.startswith("#") else f"#{channel}", "text": text}
    raise APIError(422, "invalid_parameters", f"Unknown action {action}")


async def execute_action(action: str, params: dict[str, Any]) -> dict[str, Any]:
    """Run an APPROVED action. Until an integration (Gmail/Slack via OAuth) is connected, the message is
    stored in the workspace outbox instead of being sent — never silently dropped, never sent unapproved."""
    return {
        "delivered": False,
        "status": "stored_in_outbox",
        "note": f"No {('email' if action == 'send_email' else 'chat')} integration is connected yet; "
        "the approved message is stored in the task output.",
        "params": params,
    }


# ---- deterministic calculator for the analyst (no eval) ----
_OPS: dict[type, Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}
_FUNCS: dict[str, Any] = {"sum": sum, "min": min, "max": max, "round": round, "abs": abs, "len": len}


def calculate(expr: str) -> float:
    if len(expr) > 300:
        raise ValueError("expression too long")

    def ev(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 10:
                raise ValueError("exponent too large")
            return _OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        if isinstance(node, (ast.List, ast.Tuple)):
            return [ev(e) for e in node.elts]
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
            return _FUNCS[node.func.id](*[ev(a) for a in node.args])
        raise ValueError("unsupported expression")

    result = ev(ast.parse(expr.replace(",", "") if re.fullmatch(r"[\d,.\s+\-*/()%]+", expr) else expr, mode="eval"))
    if not isinstance(result, (int, float)):
        raise ValueError("result is not a number")
    return float(result)
