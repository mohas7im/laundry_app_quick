"""Talking with Boss: our own voice service (speech to text, text to speech) and spoken answers."""
import json
import re
from decimal import ROUND_HALF_UP, Decimal

from common.results import ErrorCode

from .config import AssistantUnavailable, env_value
from .providers import post

SAY_LIMIT = 600
EMOJI = re.compile('[\U0001F000-\U0001FAFF\u2190-\u21FF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]')
TALK_MODE = (
    'You are talking aloud with Boss right now, like a phone call with his friend and business partner. Be warm, '
    'quick and natural. Chat about anything he likes, and joke lightly when the mood is good, never about a bad day, '
    'a worry or a customer. Answer first, in one to three short spoken sentences and at most 45 words. Use no Markdown, lists, symbols or emojis. Round money to whole dirhams and say '
    '"dirhams". Say dates the way people speak. Name at most three customers, and offer the rest on screen. His words come from '
    'speech recognition: if they make no sense, ask him to say it again. When something small is unclear, ask one '
    'short question instead of guessing. Never open with what you cannot do. When he wants something new or changed in the app, like the '
    'idea, ask the one question that makes it clear, and offer the closest thing you can tell him now. Say plainly that '
    'the app team has to build it, and never say that it is done, saved or sent. Never say the source, the branch or the update time: the screen shows them.'
)
MALAYALAM = re.compile('[\u0D00-\u0D7F]')
MALAYALAM_MODE = (
    'Boss is using Malayalam. Answer in natural everyday Kerala Malayalam, the way friends talk, never in formal or '
    'translated Malayalam. Call him ബോസ്. Keep the usual English business words, written in Malayalam letters: സെയിൽസ്, '
    'ഓർഡർ, ബിൽ, കസ്റ്റമർ, പേയ്മെന്റ്. Write figures with digits. Text inside blocks is in Malayalam too, but keep field '
    'names and fixed values of the blocks in English.'
)
MALAYALAM_TALK = (
    ' This is spoken: use Malayalam letters only. Write every customer name and English word in Malayalam letters too '
    '(asif villa 19 becomes ആസിഫ് വില്ല 19). Say ദിർഹം, and stay under 30 words.'
)
FOOTER = re.compile(r'\n\s*\W*(?:source|data)\b[^\n]*:.*\Z', re.I | re.S)


def talk_enabled() -> bool:
    return env_value('ASSISTANT_TALK_ENABLED', 'false').lower() == 'true'


def _service(path: str, kind: str, body: bytes, timeout: float) -> bytes:
    if not talk_enabled():
        raise AssistantUnavailable('Voice is taking a break, Boss. You can still ask me here in chat.')
    try:
        return post(env_value('VOICE_URL', 'http://live-voice:9000') + path, {'Content-Type': kind}, body, timeout)
    except AssistantUnavailable as exc:
        raise AssistantUnavailable('I lost my voice for a moment, Boss. Try again, or type to me.',
                                   ErrorCode.NOT_CONFIGURED) from exc


def hear(audio: bytes, language: str = 'en') -> str:
    """The words in a WAV recording. The recording is not stored."""
    try:
        text = json.loads(_service('/hear' + ('?lang=ml' if language == 'ml' else ''), 'audio/wav', audio, 20))['text']
    except (KeyError, TypeError, ValueError) as exc:
        raise AssistantUnavailable() from exc
    return text.strip()[:1500] if isinstance(text, str) else ''


def say(text: str) -> bytes:
    """Speech for one or two sentences, as MP3."""
    spoken = speakable(text)[:SAY_LIMIT]
    if not spoken:
        return b''
    body = json.dumps({'text': spoken, 'voice': env_value('ASSISTANT_TALK_VOICE', 'af_heart')}).encode('utf-8')
    return _service('/say', 'application/json', body, 20)


def dirhams(value: str) -> str:
    """Whole dirhams, e.g. "1,908 dirhams"."""
    return f"{Decimal(value.replace(',', '')).quantize(Decimal(1), rounding=ROUND_HALF_UP):,} dirhams"


def speakable(text: str) -> str:
    """Text as a person would read it: no Markdown, no emojis, whole dirhams."""
    text = EMOJI.sub('', text)
    text = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'(?m)^\s*(?:[-*]|\d+\.|#+)\s+', '', text).replace('*', '').replace('`', '').replace('|', ' ')
    text = re.sub(r'AED\s*(\d[\d,]*(?:\.\d+)?)', lambda match: dirhams(match[1]), text)
    text = re.sub(r'(\d[\d,]*(?:\.\d+)?)\s*(?:AED|dirhams)\b', lambda match: dirhams(match[1]), text)
    malayalam = MALAYALAM.search(text)
    if malayalam:  # The Malayalam voice reads 1908, not 1,908.
        text = re.sub(r'(\d[\d,]*(?:\.\d+)?)\s*ദിർഹം', lambda match: dirhams(match[1]), text)
        text = re.sub(r'(?<=\d),(?=\d)', '', text.replace('dirhams', 'ദിർഹം'))
    text = re.sub(r'\s*%', ' ശതമാനം' if malayalam else ' percent', text)
    text = re.sub(r'#\s*(?=\d)', 'number ', text)
    return re.sub(r'\s+', ' ', text).strip()
