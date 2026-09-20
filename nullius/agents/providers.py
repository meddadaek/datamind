"""Model providers.

The point of this module is that "is real AI running?" becomes a question with a
checkable answer instead of a claim. Every provider reports its own status, the
server exposes it, and the UI shows it in the top bar — so the tool can never
quietly pretend a language model produced something the rule layer produced.

Three ways to get a real model, in the order they are auto-detected:

  1. Ollama on localhost — free, no account, no card, fully offline once pulled.
  2. Hugging Face Inference — free tier, email-only signup, no card.
  3. Any OpenAI-compatible endpoint — for users who already have one.

If none is reachable the deterministic rule layer runs, and says so.
"""
from __future__ import annotations
import json, os, re, time
from dataclasses import dataclass, asdict
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "out" / "ai_config.json"
CACHE = Path(__file__).resolve().parent.parent / "out" / ".cache"
CACHE.mkdir(parents=True, exist_ok=True)

OLLAMA_URL = os.getenv("OLLAMA_HOST", "http://localhost:11434")
HF_URL = "https://router.huggingface.co/v1/chat/completions"
HF_MODELS = ["Qwen/Qwen2.5-72B-Instruct", "meta-llama/Llama-3.3-70B-Instruct",
             "mistralai/Mistral-7B-Instruct-v0.3"]


@dataclass
class Status:
    kind: str          # ollama | huggingface | openai | heuristic
    label: str         # what the UI shows
    live: bool         # is a real model actually answering?
    model: str = ""
    detail: str = ""
    latency_ms: int | None = None

    def to_dict(self):
        return asdict(self)


def load_config() -> dict:
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(cfg: dict):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    _PROBE_CACHE.update(at=0.0, value=None, cfg=None)


# ─────────────────────────────────────────────────────────────── providers
class Provider:
    kind = "base"

    def status(self) -> Status:
        raise NotImplementedError

    def chat(self, system: str, user: str, json_mode=True, max_tokens=1400) -> str:
        raise NotImplementedError


class OllamaProvider(Provider):
    kind = "ollama"

    def __init__(self, model: str | None = None, url: str = OLLAMA_URL):
        self.url = url.rstrip("/")
        self.model = model

    def _tags(self):
        import requests
        r = requests.get(f"{self.url}/api/tags", timeout=0.4)
        r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]

    def status(self) -> Status:
        try:
            t0 = time.perf_counter()
            models = self._tags()
            ms = int((time.perf_counter() - t0) * 1000)
            if not models:
                return Status(self.kind, "Ollama running, no model pulled", False,
                              detail="run:  ollama pull qwen2.5:7b")
            self.model = self.model or models[0]
            return Status(self.kind, "Ollama (local)", True, self.model,
                          f"{len(models)} model(s) available", ms)
        except Exception as e:
            return Status(self.kind, "Ollama not reachable", False, detail=str(e)[:90])

    def chat(self, system, user, json_mode=True, max_tokens=1400):
        import requests
        if not self.model:
            self.model = self._tags()[0]
        r = requests.post(f"{self.url}/api/chat", timeout=180, json={
            "model": self.model, "stream": False,
            "options": {"temperature": 0.15, "num_predict": max_tokens},
            **({"format": "json"} if json_mode else {}),
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}]})
        r.raise_for_status()
        return r.json()["message"]["content"]


class HFProvider(Provider):
    kind = "huggingface"

    def __init__(self, token: str | None = None, model: str | None = None):
        self.token = token or os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_API_KEY")
        self.models = [model] if model else HF_MODELS

    def status(self) -> Status:
        if not self.token:
            return Status(self.kind, "No Hugging Face token", False,
                          detail="free, email-only signup at huggingface.co/settings/tokens")
        return Status(self.kind, "Hugging Face", True, self.models[0],
                      "token configured")

    def chat(self, system, user, json_mode=True, max_tokens=1400):
        import requests
        last = None
        for model in self.models:
            for attempt in range(3):
                try:
                    r = requests.post(HF_URL, timeout=120,
                                      headers={"Authorization": f"Bearer {self.token}"},
                                      json={"model": model, "temperature": 0.15,
                                            "max_tokens": max_tokens,
                                            **({"response_format": {"type": "json_object"}}
                                               if json_mode else {}),
                                            "messages": [{"role": "system", "content": system},
                                                         {"role": "user", "content": user}]})
                    if r.status_code == 429:
                        time.sleep(3 * (attempt + 1)); continue
                    r.raise_for_status()
                    return r.json()["choices"][0]["message"]["content"]
                except Exception as e:
                    last = e
                    time.sleep(1.2 * (attempt + 1))
        raise RuntimeError(f"Hugging Face inference failed: {last}")


class OpenAICompatProvider(Provider):
    kind = "openai"

    def __init__(self, base_url: str, api_key: str, model: str):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model

    def status(self) -> Status:
        ok = bool(self.base_url and self.model)
        return Status(self.kind, "OpenAI-compatible endpoint", ok, self.model,
                      self.base_url if ok else "base_url and model required")

    def chat(self, system, user, json_mode=True, max_tokens=1400):
        import requests
        r = requests.post(f"{self.base_url}/chat/completions", timeout=120,
                          headers={"Authorization": f"Bearer {self.api_key}"},
                          json={"model": self.model, "temperature": 0.15,
                                "max_tokens": max_tokens,
                                **({"response_format": {"type": "json_object"}} if json_mode else {}),
                                "messages": [{"role": "system", "content": system},
                                             {"role": "user", "content": user}]})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


class HeuristicProvider(Provider):
    """No model. Callers fall back to their rule-based path."""
    kind = "heuristic"

    def status(self) -> Status:
        return Status(self.kind, "Rule engine only", False,
                      detail="every result comes from deterministic code; connect a model for "
                             "semantic typing, narrative summaries and Ask-your-data")

    def chat(self, system, user, json_mode=True, max_tokens=1400):
        raise RuntimeError("no model configured")


# ─────────────────────────────────────────────────────────── selection
# Detection is a network call. Without a cache every API request pays for a
# connection attempt to a service that is usually not installed, which made the
# whole app feel several seconds slower than it is.
_PROBE_CACHE: dict = {"at": 0.0, "value": None, "cfg": None}
PROBE_TTL = 20.0


def build(cfg: dict | None = None) -> Provider:
    cfg = cfg if cfg is not None else load_config()
    kind = cfg.get("kind", "auto")

    if kind == "ollama":
        return OllamaProvider(cfg.get("model"), cfg.get("base_url") or OLLAMA_URL)
    if kind == "huggingface":
        return HFProvider(cfg.get("api_key"), cfg.get("model"))
    if kind == "openai":
        return OpenAICompatProvider(cfg.get("base_url", ""), cfg.get("api_key", ""),
                                    cfg.get("model", ""))
    if kind == "heuristic":
        return HeuristicProvider()

    # auto: local first (free, private), then a configured HF token
    ol = OllamaProvider()
    if ol.status().live:
        return ol
    hf = HFProvider(cfg.get("api_key"))
    if hf.status().live:
        return hf
    return HeuristicProvider()


def probe(cfg: dict | None = None, force: bool = False) -> dict:
    """What the UI shows. Also lists what the user could switch to."""
    cfg_key = json.dumps(cfg or load_config(), sort_keys=True)
    if (not force and _PROBE_CACHE["value"] is not None
            and _PROBE_CACHE["cfg"] == cfg_key
            and time.time() - _PROBE_CACHE["at"] < PROBE_TTL):
        return _PROBE_CACHE["value"]
    cfg = cfg if cfg is not None else load_config()
    ol = OllamaProvider().status()          # detect once, reuse below
    hf = HFProvider(cfg.get("api_key")).status()
    kind = cfg.get("kind", "auto")
    if kind == "auto":
        active = (OllamaProvider() if ol.live else
                  HFProvider(cfg.get("api_key")) if hf.live else HeuristicProvider())
        st = ol if ol.live else hf if hf.live else HeuristicProvider().status()
    else:
        active = build(cfg)
        st = active.status()
    options = [ol.to_dict(), hf.to_dict()]
    out = {"active": st.to_dict(), "options": options,
           "configured_kind": cfg.get("kind", "auto")}
    _PROBE_CACHE.update(at=time.time(), value=out, cfg=cfg_key)
    return out
