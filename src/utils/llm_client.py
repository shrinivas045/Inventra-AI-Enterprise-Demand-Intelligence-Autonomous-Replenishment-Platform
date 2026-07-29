"""
Inventra AI — shared LLM helper for Agents 2 and 3.

How this talks to the GPU server (important for beginners):
  You open a MobaXterm SSH tunnel yourself (Tools → Tunneling → Start all tunnels).
  That forwards YOUR laptop port 11434 → GPU box 127.0.0.1:11434 (Ollama default).
  This Python code only checks "is the door open?" and then POSTs to Ollama.
  We NEVER open, manage, or reconnect an SSH tunnel from code.

  No extra pip library is required for this file — it uses Python's built-in
  socket + urllib modules only.

VRAM note (CDAC PARAM Shavak, ~20–25GB):
  Llama 3 8B and a quantized DeepSeek-R1 (7B/8B, 4-bit/8-bit) should each
  fit comfortably on their own. If we ever need BOTH models loaded in VRAM
  at the same time, check headroom with `nvidia-smi` on the server first —
  ask the project owner before adding concurrent-loading logic.

How to use:
  from src.utils.llm_client import call_llm, is_ollama_reachable
  text = call_llm("Explain this forecast", model_name="llama3")
"""

import json
import socket
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from src.utils.config import load_config


def parse_ollama_host_port(base_url):
    """
    Turn OLLAMA_BASE_URL into host + port for the socket check.

    Input:
      base_url — e.g. "http://127.0.0.1:11434"
    Output:
      (host, port) tuple, e.g. ("127.0.0.1", 11434)
    """
    parsed = urlparse(base_url)
    host = parsed.hostname or "127.0.0.1"
    # Default Ollama port if the URL forgot to include one
    port = parsed.port or 11434
    return host, port


def is_ollama_reachable(host=None, port=None, timeout=1.5):
    """
    Quick check: can we connect to the forwarded Ollama port?

    This mirrors glancing at MobaXterm's tunnel status — we only confirm
    the door is open. We do NOT start the tunnel ourselves.

    Inputs:
      host    — usually 127.0.0.1 (from OLLAMA_BASE_URL if omitted)
      port    — usually 11434
      timeout — seconds to wait (short on purpose)
    Output:
      True if a TCP connection succeeds, else False
    """
    if host is None or port is None:
        config = load_config()
        host, port = parse_ollama_host_port(config["OLLAMA_BASE_URL"])

    print(f"Step: checking if Ollama is reachable at {host}:{port} ...")
    try:
        # Create a plain TCP socket and try to connect
        sock = socket.create_connection((host, int(port)), timeout=timeout)
        sock.close()
        print("  Ollama port is open (tunnel looks OK).")
        return True
    except OSError as error:
        print(f"  Ollama port check failed: {error}")
        return False


def call_llm(
    prompt,
    model_name,
    system_prompt="You are a helpful inventory assistant.",
    config=None,
):
    """
    Call one Ollama model through the local forwarded port.

    Inputs:
      prompt        — the user question / task text
      model_name    — e.g. config["LLAMA3_MODEL_NAME"] or DEEPSEEK_MODEL_NAME
      system_prompt — short role instruction for the model
      config        — optional load_config() dict (loaded automatically if omitted)
    Output:
      Model reply as a plain string, or None if the call failed
    """
    if config is None:
        config = load_config()

    base_url = config["OLLAMA_BASE_URL"].rstrip("/")
    host, port = parse_ollama_host_port(base_url)

    # Gate: do not spam HTTP if the tunnel is clearly down
    if not is_ollama_reachable(host=host, port=port):
        print(
            f"Can't reach the GPU server on port {port} — "
            "open MobaXterm and click 'Start all tunnels', then try again."
        )
        return _maybe_fallback(prompt, model_name, config)

    url = f"{base_url}/api/generate"
    payload = {
        "model": model_name,
        "prompt": prompt,
        "system": system_prompt,
        "stream": False,
    }
    body = json.dumps(payload).encode("utf-8")
    request = Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    print(f"Step: calling Ollama model '{model_name}' ...")
    try:
        with urlopen(request, timeout=120) as response:
            raw = response.read().decode("utf-8")
        data = json.loads(raw)
        # Ollama returns the text in the "response" field
        text = data.get("response", "")
        print("  LLM reply received.")
        return text
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, OSError) as error:
        print(f"  ERROR calling Ollama: {error}")
        # 404 usually means the model name is wrong OR not pulled yet on the GPU box
        if isinstance(error, HTTPError) and error.code == 404:
            print(
                f"  Hint: on the GPU server run: ollama pull {model_name}\n"
                "  Then set LLAMA3_MODEL_NAME / DEEPSEEK_MODEL_NAME in .env "
                "to match `ollama list`."
            )
        return _maybe_fallback(prompt, model_name, config)


def _maybe_fallback(prompt, model_name, config):
    """
    Optional cloud fallback hook (OFF by default).

    We have NOT chosen a cloud provider yet, so this only prints a message
    and returns None. Do not hardcode any API key here.

    Inputs:
      prompt / model_name — unused for now (kept for a future provider call)
      config — must include LLM_FALLBACK_ENABLED
    Output:
      Always None today
    """
    enabled = str(config.get("LLM_FALLBACK_ENABLED", "false")).lower() == "true"
    if enabled:
        print(
            "LLM_FALLBACK_ENABLED=true — would fall back to a cloud API here."
        )
        # TODO: ask me which provider (Groq/OpenAI/Anthropic) before wiring this in
        # We haven't chosen a fallback provider yet, so don't guess one.
        # Never hardcode any API key.
        _ = (prompt, model_name, config.get("LLM_FALLBACK_API_KEY", ""))
    return None


if __name__ == "__main__":
    # Tiny self-test: only checks reachability (safe even if tunnel is off)
    try:
        cfg = load_config()
        host, port = parse_ollama_host_port(cfg["OLLAMA_BASE_URL"])
        ok = is_ollama_reachable(host=host, port=port)
        print("Reachable =", ok)
        if ok:
            reply = call_llm(
                "Reply with exactly: ping-ok",
                model_name=cfg["LLAMA3_MODEL_NAME"],
                config=cfg,
            )
            print("Sample reply:", reply)
        else:
            print("Self-test finished (tunnel not up — that is OK for now).")
    except Exception as error:
        print("ERROR in llm_client self-test:", error)
