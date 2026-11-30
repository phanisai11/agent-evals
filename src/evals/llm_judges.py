"""Real LLM judge adapters — stdlib HTTP only, no dependencies.

Production judges need an actual model behind the rubric. These adapters
wrap provider APIs and normalize responses to the judge contract:

  pointwise: {"score": 0..1, "reason": str}
  pairwise:  {"winner": "a"|"b"|"tie", "reason": str}

Adapters:
  anthropic_judge(api_key, model, ...)   — Anthropic Messages API
  openai_compatible_judge(base_url, ...) — any /chat/completions endpoint:
      OpenAI, Azure OpenAI, LiteLLM, Ollama, vLLM, Bedrock proxies.

Keys come from arguments/env — never hardcoded. All calls have a timeout.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from typing import Any, Callable, Optional

DEFAULT_POINTWISE_TEMPLATE = """You are a strict evaluation judge.

Rubric:
{rubric}

Input:
{input}

Actual output:
{actual}

Expected/reference:
{expected}

Score the actual output 0.0-1.0 against the rubric. Respond with JSON only:
{{"score": <float>, "reason": "<one sentence>"}}"""

DEFAULT_PAIRWISE_TEMPLATE = """You are a strict evaluation judge.

Rubric:
{rubric}

Input:
{input}

Candidate A:
{a}

Candidate B:
{b}

Which candidate better satisfies the rubric? Respond with JSON only:
{{"winner": "a"|"b"|"tie", "reason": "<one sentence>"}}"""


def _post_json(url: str, headers: dict, payload: dict,
               timeout: float = 60.0) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **headers},
        method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def parse_grade(text: str) -> dict:
    """Extract {score,reason} or {winner,reason} from model output."""
    text = text.strip()
    # find first JSON object
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            obj = json.loads(m.group(0))
            if "winner" in obj:
                w = str(obj["winner"]).lower()
                return {"winner": w if w in ("a", "b", "tie") else "tie",
                        "reason": str(obj.get("reason", ""))[:500]}
            if "score" in obj:
                try:
                    s = max(0.0, min(1.0, float(obj["score"])))
                except (TypeError, ValueError):
                    s = 0.0
                return {"score": s,
                        "reason": str(obj.get("reason", ""))[:500]}
        except json.JSONDecodeError:
            pass
    return {"score": 0.0, "reason": f"unparseable judge output: "
            f"{text[:200]}", "raw": text[:500]}


def _extract_openai_text(resp: dict) -> str:
    try:
        return resp["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        return ""


def openai_compatible_judge(base_url: str,
                            api_key: Optional[str] = None,
                            model: str = "gpt-4o-mini",
                            template: str = DEFAULT_POINTWISE_TEMPLATE,
                            temperature: float = 0.0,
                            timeout: float = 60.0):
    """Judge via any OpenAI-compatible /chat/completions endpoint.

    Works with: OpenAI, Azure OpenAI ({endpoint}/openai/deployments/...),
    LiteLLM proxy, Ollama (http://localhost:11434/v1), vLLM, Bedrock
    proxies. api_key defaults to OPENAI_API_KEY env.
    """
    key = api_key or os.environ.get("OPENAI_API_KEY", "")
    url = base_url.rstrip("/") + "/chat/completions"

    def call(prompt: str) -> dict:
        payload = {"model": model, "temperature": temperature,
                   "messages": [{"role": "user", "content": prompt}]}
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        resp = _post_json(url, headers, payload, timeout)
        return parse_grade(_extract_openai_text(resp))

    from .judge import rubric_judge, pairwise_template_judge
    pointwise = rubric_judge(template, call)
    pairwise = pairwise_template_judge(
        template if "{a}" in template else DEFAULT_PAIRWISE_TEMPLATE,
        call)
    return pointwise, pairwise


def anthropic_judge(api_key: Optional[str] = None,
                    model: str = "claude-haiku-4-5",
                    template: str = DEFAULT_POINTWISE_TEMPLATE,
                    max_tokens: int = 300,
                    timeout: float = 60.0):
    """Judge via Anthropic Messages API. Key from ANTHROPIC_API_KEY env."""
    key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
    url = "https://api.anthropic.com/v1/messages"
    headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}

    def call(prompt: str) -> dict:
        payload = {"model": model, "max_tokens": max_tokens,
                   "messages": [{"role": "user", "content": prompt}]}
        resp = _post_json(url, headers, payload, timeout)
        text = "".join(b.get("text", "")
                       for b in resp.get("content", [])
                       if b.get("type") == "text")
        return parse_grade(text)

    from .judge import rubric_judge, pairwise_template_judge
    pointwise = rubric_judge(template, call)
    pairwise = pairwise_template_judge(
        template if "{a}" in template else DEFAULT_PAIRWISE_TEMPLATE,
        call)
    return pointwise, pairwise


def mock_llm_judge(responses: Optional[list[dict]] = None):
    """Deterministic fake 'LLM' for tests/demos — returns canned grades
    in sequence (or a default). Lets you exercise the full judge path
    offline."""
    seq = list(responses or [])

    def call(prompt: str) -> dict:
        if seq:
            return seq.pop(0)
        return {"score": 0.5, "reason": "mock default"}

    from .judge import rubric_judge
    return rubric_judge(DEFAULT_POINTWISE_TEMPLATE, call)
