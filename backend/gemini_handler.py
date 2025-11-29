import os
import re
import json

# Try import Google GenAI SDK
try:
    from google import genai
    HAS_GENAI = True
except Exception:
    HAS_GENAI = False

ALLOWED_ACTIONS = {"open_app", "open_folder"}
ALLOWED_TARGETS = {"calculator","notepad","downloads","documents","pictures","desktop"}

def _mock_ask(user_text: str):
    normalized = user_text.strip().lower()
    if "open calculator" in normalized:
        return ("Okay — opening calculator.", {"action":"open_app","target":"calculator"})
    if "open notepad" in normalized or "open textedit" in normalized:
        return ("Okay — opening notepad.", {"action":"open_app","target":"notepad"})
    if normalized.startswith("open "):
        parts = normalized.split()
        last = parts[-1].replace("folder","").strip()
        alias = {"download":"downloads","downloads":"downloads","docs":"documents","document":"documents","pictures":"pictures","pics":"pictures","photos":"pictures","desktop":"desktop"}
        t = alias.get(last, last)
        if t in ALLOWED_TARGETS:
            return (f"Okay — opening {t}.", {"action":"open_folder","target":t})
    return (f"You said: {user_text}", None)

def _validate_command(cmd):
    if not isinstance(cmd, dict):
        return None
    action = cmd.get("action")
    target = str(cmd.get("target","")).strip().lower()
    if action not in ALLOWED_ACTIONS:
        return None
    if target not in ALLOWED_TARGETS:
        return None
    return {"action": action, "target": target}

def ask_gemini(user_text: str):
    """
    Returns (reply_text, command_or_None).
    Uses Gemini SDK if available and GEMINI_API_KEY is set; otherwise falls back to mock.
    """
    if not HAS_GENAI or not os.getenv("GEMINI_API_KEY"):
        return _mock_ask(user_text)

    try:
        client = genai.Client()
        system = (
            "You are AURA, a local desktop assistant. When the user asks to open a folder or app, "
            "respond with a JSON object only: {\"reply\": \"<text>\", \"command\": {\"action\":\"open_app\"|\"open_folder\", \"target\":\"downloads\"}}. "
            "Allowed targets: calculator, notepad, downloads, documents, pictures, desktop."
        )
        prompt = system + "\nUser: " + user_text

        response = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)

        text_out = None
        try:
            text_out = getattr(response, "text", None)
        except Exception:
            text_out = None

        if not text_out:
            try:
                cand = getattr(response, "candidates", None)
                if cand:
                    first = cand[0]
                    parts = getattr(first, "content", None) or (first.get("content") if isinstance(first, dict) else None)
                    if isinstance(parts, list):
                        pieces = []
                        for p in parts:
                            if isinstance(p, dict) and p.get("type") == "text":
                                pieces.append(p.get("text",""))
                            elif isinstance(p, str):
                                pieces.append(p)
                        text_out = "".join(pieces).strip()
            except Exception:
                text_out = None

        if text_out:
            m = re.search(r"(\{[\s\S]*\})", text_out)
            if m:
                try:
                    parsed = json.loads(m.group(1))
                    reply_text = parsed.get("reply") or ""
                    cmd = parsed.get("command")
                    validated = _validate_command(cmd) if cmd else None
                    if validated is None and cmd:
                        return (reply_text or text_out, None)
                    return (reply_text or text_out, validated)
                except json.JSONDecodeError:
                    return (text_out, None)
        return (text_out or str(response), None)
    except Exception as e:
        print("Gemini SDK error (fallback to mock):", repr(e))
        return _mock_ask(user_text)
