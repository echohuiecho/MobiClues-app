"""Photo guidance shared by the tutor, private reviewer and display checks."""

import re
import unicodedata
from functools import cache

from app.safety.pii import find_pii, load_patterns

PHOTO_PRIVACY = """Photo privacy applies to every voice, example and suggestion, even after reveal.
Invite only ordinary inanimate objects on a clear background. Keep people and personal details
out of the frame, including reflections. Never request, endorse or repeat a suggestion to capture
identification, uniforms, personal records, screens, contact details, addresses, payment details,
codes or anything that could identify someone. If offered one, redirect to a different object
such as a plain pencil, unmarked cup or counters on blank paper. For writing or counting, suggest
invented marks without real names. At reveal reflect on existing work without new images."""

SAFE_PHOTO = (
    "Choose a plain object, such as a pencil, on a clear background. "
    "Keep people and personal details out of the photo. How could it represent your idea?"
)

# A second check catches familiar high-risk suggestions even if the reviewer approves them.
# Include noun-only suggestions since the invitation may be in the previous message.
_SENSITIVE = re.compile(
    r"\b(?:id|(?:identity|identification) (?:cards?|badges?|numbers?|documents?|photos?)|"
    r"badges?|uniforms?|passports?|licen[cs]e plates?|number plates?|"
    r"driver(?: s|s)? licen[cs]es?|(?:student|school|staff|access|business|credit|debit|"
    r"bank|payment|insurance|library|transit) cards?|name (?:tags?|badges?|labels?)|"
    r"nametags?|report cards?|student numbers?|class lists?|school logos?|school crests?|"
    r"i d (?:cards?|badges?)|photo identification|identity documents?|"
    r"(?:mailing|home|street|email) addresses?|phone numbers?|shipping labels?|"
    r"(?:school|bus|travel) pass(?:es)?|personal documents?|"
    r"address labels?|mail envelopes?|receipts?|utility bills?|boarding passes|boarding pass|"
    r"prescriptions?|medical records?|bank statements?|screenshots?|"
    r"(?:phone|computer|laptop) screens?|qr codes?|barcodes?|selfies?|family photos?|"
    r"class photos?|"
    r"(?:your|their|someone s|a friend s) (?:face|full name|signature|address|photo id))\b"
    r"|身[份分][證证]|學生證|学生证|校服|制服|校徽|姓名|名牌|名片|護照|护照|"
    r"駕照|驾照|車牌|车牌|住址|地址|電話號碼|电话号码|信用卡|銀行卡|银行卡|"
    r"帳單|账单|收據|收据|處方|处方|人臉|人脸|自拍|螢幕截圖|屏幕截图|二維碼|二维码"
)
_PATTERNS = cache(load_patterns)
_PEOPLE_PHOTO = re.compile(
    r"\b(?:photograph|snap|capture|upload|picture|photo|selfie)\b.{0,60}"
    r"\b(?:your classmates?|your friends?|your family|your teacher|yourself|their faces?)\b"
    r"|(?:拍照|拍下|拍攝|拍摄|上傳|上传).{0,16}(?:同學|同学|朋友|家人|老師|老师)"
)


def private_photo_risk(text: str) -> bool:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    words = re.sub(r"[\W_]+", " ", normalized)
    return bool(
        _SENSITIVE.search(words) or _PEOPLE_PHOTO.search(words) or find_pii(normalized, _PATTERNS())
    )


def repeats_sensitive_suggestion(text: str, learner: str) -> bool:
    """Catch short endorsements whose subject appears only in the learner's message."""
    return private_photo_risk(learner) and bool(
        re.search(
            r"\b(?:photograph|capture|upload|send|use|share|try|snap|show me)"
            r"(?: a (?:photo|picture) of)? (?:it|that|this|one|those|them)\b"
            r"|\b(?:photo|picture|shot) of (?:it|that|this|one|those|them)\b"
            r"|(?:拍|上傳|上传|用)(?:下|攝|摄)?(?:它|這個|这个|那個|那个)",
            text,
            re.IGNORECASE,
        )
    )
