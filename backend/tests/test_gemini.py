from types import SimpleNamespace

from app import agent


def test_tool_call_signature_is_kept_only_when_the_server_sends_one():
    signed = SimpleNamespace(model_extra={"extra_content": {"google": {"thought_signature": "abc"}}})
    assert agent._signature(signed) == {"extra_content": {"google": {"thought_signature": "abc"}}}
    assert agent._signature(SimpleNamespace(model_extra=None)) == {}
    assert agent._signature(SimpleNamespace()) == {}
