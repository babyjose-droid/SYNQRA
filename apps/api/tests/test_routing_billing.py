from synqra_api.billing import cost_credits
from synqra_api.config import get_settings
from synqra_api.providers.registry import load_registry
from synqra_api.routing import classify_intent, route


def registry():
    s = get_settings()
    return load_registry(s.model_registry_path, s)


def test_classify_intent():
    assert classify_intent("Write a Python function to dedupe rows") == "coding"
    assert classify_intent("Draft a launch email") == "writing"
    assert classify_intent("Summarise this report") == "summarise"
    assert classify_intent("hello there") == "chat"


def test_cheap_model_wins_simple_chat_but_not_writing():
    reg = registry()
    assert route(reg, "hello there", context_tokens=100).primary.id == "mock-fast"
    d = route(reg, "Draft a launch email for our product", context_tokens=100)
    assert d.primary.id == "mock-pro"  # mock-fast is below the writing quality bar
    filtered = {c.model.id: c.reason for c in d.candidates if not c.eligible}
    assert "below" in filtered["mock-fast"]


def test_unconfigured_providers_are_not_available():
    ids = {m.id for m in registry().available()}
    assert ids == {"mock-fast", "mock-pro"}  # no API keys in tests


def test_tenant_allowlist_and_preference():
    reg = registry()
    assert route(reg, "hi", context_tokens=10, allowed_providers=["openai"]).primary is None
    assert route(reg, "hi", context_tokens=10, preferred_model="mock-pro").primary.id == "mock-pro"


def test_cost_is_integer_ceiling():
    pro = next(m for m in registry().models if m.id == "mock-pro")
    assert cost_credits(pro, 1000, 1000) == 36
    assert cost_credits(pro, 1, 1) == 1  # 0.036 rounds up
    assert cost_credits(pro, 0, 0) == 0
