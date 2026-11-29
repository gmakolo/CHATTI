"""One opt-in CHATTI writing-assistance service backed by OpenAI Responses."""
import json
import os
from datetime import timedelta
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flask import Blueprint, current_app, jsonify, request, session

chat_ai_bp = Blueprint("chat_ai", __name__, url_prefix="/ai")
db = User = AIUsage = None
can_access_conversation = utcnow = None

TASK_INSTRUCTIONS = {
    "improve": "Improve clarity and flow while preserving the author's meaning and voice.",
    "grammar": "Correct spelling, punctuation, and grammar. Preserve the original meaning and wording as much as possible.",
    "professional": "Rewrite this message in a clear, respectful professional tone. Preserve its meaning.",
    "friendly": "Rewrite this message in a warm, friendly tone. Preserve its meaning.",
    "shorter": "Make this message more concise without losing its key information.",
    "expand": "Expand this draft with helpful detail while preserving the author's intent. Do not invent facts.",
    "write": "Write a concise message based only on the user's idea. Do not invent specific facts or commitments.",
    "tone": "Rewrite this message in the requested tone while preserving its meaning.",
    "translate": "Translate the provided text into the requested language. Return only the translation.",
    "reply": "Suggest exactly three short, distinct reply options to the single incoming message supplied. Put each option on its own line. Do not infer private context or another person's intent.",
    "explain": "Explain the wording and tone of this single message. Mention plausible readings when wording is ambiguous, and do not claim certainty about the sender's intentions.",
}


def configure_chat_ai(database, *, user_model, usage_model, conversation_access, now_function):
    """Bind app dependencies after app.py defines them, avoiding a reverse import."""
    global db, User, AIUsage, can_access_conversation, utcnow
    db, User, AIUsage = database, user_model, usage_model
    can_access_conversation, utcnow = conversation_access, now_function
    return chat_ai_bp


def generate_assistance(action, text, *, language="", tone=""):
    """Send only caller-selected text. No conversation ID or history is used."""
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("CHATTI AI is not configured yet")
    model = os.environ.get("CHATTI_OPENAI_MODEL", "gpt-6.2-astra").strip()
    instruction = TASK_INSTRUCTIONS[action]
    if action == "translate":
        instruction += f" Target language: {language}."
    if action == "tone":
        instruction += f" Requested tone: {tone}."
    payload = json.dumps({
        "model": model,
        "instructions": instruction,
        "input": text,
        "store": False,
        "max_output_tokens": 450,
    }).encode("utf-8")
    request_obj = Request(
        "https://api.openai.com/v1/responses", data=payload, method="POST",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    try:
        with urlopen(request_obj, timeout=30) as response:
            result = json.loads(response.read(256 * 1024).decode("utf-8"))
    except HTTPError as error:
        current_app.logger.warning("CHATTI AI provider returned HTTP %s", error.code)
        raise RuntimeError("CHATTI AI could not complete that request") from None
    except (URLError, TimeoutError, OSError, ValueError):
        current_app.logger.warning("CHATTI AI provider request failed")
        raise RuntimeError("CHATTI AI is temporarily unavailable") from None
    output = result.get("output_text") if isinstance(result, dict) else None
    if not output and isinstance(result, dict):
        chunks = []
        for item in result.get("output", []):
            for part in item.get("content", []):
                if part.get("type") == "output_text" and isinstance(part.get("text"), str):
                    chunks.append(part["text"])
        output = "\n".join(chunks)
    output = output.strip() if isinstance(output, str) else ""
    if not output:
        raise RuntimeError("CHATTI AI returned an empty suggestion")
    return output[:5000]


@chat_ai_bp.post("/message-assist")
def message_assist():
    user_id = session.get("user_id")
    if not user_id or not db.session.get(User, user_id):
        return jsonify(ok=False, error="Sign in to use CHATTI AI"), 401
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify(ok=False, error="Invalid request"), 400
    action = payload.get("action")
    text = payload.get("text")
    peer_id = payload.get("friend_id")
    language = (payload.get("language") or "").strip()[:60]
    tone = (payload.get("tone") or "").strip()[:80]
    if action not in TASK_INSTRUCTIONS:
        return jsonify(ok=False, error="Choose a valid writing action"), 400
    if not isinstance(text, str) or not text.strip() or len(text) > 2000:
        return jsonify(ok=False, error="Enter one message or idea of up to 2,000 characters"), 400
    if action == "translate" and not language:
        return jsonify(ok=False, error="Choose a language for translation"), 400
    if action == "tone" and not tone:
        return jsonify(ok=False, error="Enter the tone you want"), 400
    if not isinstance(peer_id, int) or peer_id == user_id or not can_access_conversation(user_id, peer_id):
        return jsonify(ok=False, error="This conversation is unavailable"), 404

    cutoff = utcnow() - timedelta(hours=1)
    recent_count = AIUsage.query.filter(AIUsage.user_id == user_id, AIUsage.created_at >= cutoff).count()
    if recent_count >= 20:
        return jsonify(ok=False, error="CHATTI AI is limited to 20 requests per hour"), 429
    # Store quota metadata only; never persist the submitted message text.
    db.session.add(AIUsage(user_id=user_id, action=action, created_at=utcnow()))
    db.session.commit()
    try:
        suggestion = generate_assistance(action, text.strip(), language=language, tone=tone)
    except RuntimeError as error:
        message = str(error)
        status = 503
        return jsonify(ok=False, error=message), status
    return jsonify(ok=True, suggestion=suggestion, action=action, processed_by="CHATTI AI"), 200
