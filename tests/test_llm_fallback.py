"""Primary Gemini call timing out / overloaded → answer comes from the fallback model."""

from unittest.mock import MagicMock, patch

import pytest
from google.api_core.exceptions import DeadlineExceeded, ResourceExhausted, ServiceUnavailable

from app.agents.helpers import llm_utils


def _llm(result=None, error=None):
    llm = MagicMock()
    bound = llm.bind.return_value
    llm.invoke.side_effect = error
    llm.invoke.return_value = result
    bound.invoke.side_effect = error
    bound.invoke.return_value = result
    return llm


@pytest.mark.parametrize("error", [DeadlineExceeded("slow"), ServiceUnavailable("overloaded")])
def test_transient_error_uses_fallback(error):
    primary, fallback = _llm(error=error), _llm(result="fallback answer")
    with patch.object(llm_utils, "_get_fallback_llm", return_value=fallback):
        assert llm_utils._invoke_llm_with_limit(primary, [], 100) == "fallback answer"


def test_non_api_error_is_not_swallowed():
    primary, fallback = _llm(error=ValueError("bad prompt")), _llm(result="unused")
    with patch.object(llm_utils, "_get_fallback_llm", return_value=fallback):
        with pytest.raises(ValueError):
            llm_utils._invoke_llm_with_limit(primary, [], 100)


def test_fallback_quota_exhausted_retries_primary_with_long_timeout():
    """Free-tier fallback hits 429 → last primary attempt (extended timeout) answers."""
    primary = MagicMock()
    primary.__class__.__name__ = "ChatGoogleGenerativeAI"
    primary.thinking_budget = None
    first, last = MagicMock(), MagicMock()
    first.invoke.side_effect = DeadlineExceeded("slow")
    last.invoke.return_value = "slow but answered"
    primary.bind.side_effect = lambda **kw: last if "timeout" in kw else first
    fallback = _llm(error=ResourceExhausted("quota"))
    with patch.object(llm_utils, "_get_fallback_llm", return_value=fallback):
        assert llm_utils._invoke_llm_with_limit(primary, [], 100) == "slow but answered"
    assert primary.bind.call_args.kwargs["timeout"] == llm_utils.get_settings().llm_last_attempt_timeout


def test_no_fallback_configured_last_attempt_error_propagates():
    primary = _llm(error=DeadlineExceeded("slow"))
    with patch.object(llm_utils, "_get_fallback_llm", return_value=None):
        with pytest.raises(DeadlineExceeded):
            llm_utils._invoke_llm_with_limit(primary, [], 100)


def test_success_does_not_touch_fallback():
    primary = _llm(result="primary answer")
    with patch.object(llm_utils, "_get_fallback_llm") as get_fallback:
        assert llm_utils._invoke_llm_with_limit(primary, [], 100) == "primary answer"
        get_fallback.assert_not_called()


def test_content_text_handles_gemini3_block_list():
    blocks = [{"type": "text", "text": "Nghĩa vụ ", "extras": {"signature": "abc"}}, {"type": "text", "text": "của môi giới"}]
    assert llm_utils._content_text(blocks) == "Nghĩa vụ của môi giới"
    assert llm_utils._content_text("plain") == "plain"
