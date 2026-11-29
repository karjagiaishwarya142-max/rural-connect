import json
from functools import lru_cache
from pathlib import Path
from flask import current_app, request, session
from flask_login import current_user


def _translations_dir() -> Path:
    return Path(current_app.config["TRANSLATIONS_DIR"])


@lru_cache(maxsize=64)
def _load_json_cached(filepath: str) -> dict:
    path = Path(filepath)
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def clear_translation_cache() -> None:
    _load_json_cached.cache_clear()


def get_language_registry() -> list[dict]:
    """Return all 35 planned Indian languages with their status and native names."""
    reg_path = _translations_dir() / "registry.json"
    data = _load_json_cached(str(reg_path))
    return data.get("languages", [])


def get_supported_codes() -> set[str]:
    return {item["code"] for item in get_language_registry()}


def get_active_starter_languages() -> list[dict]:
    """Return languages that currently have translation files on disk."""
    tdir = _translations_dir()
    langs = []
    for item in get_language_registry():
        if (tdir / f"{item['code']}.json").exists():
            langs.append(item)
    return langs


def get_current_language() -> str:
    """Resolve active language from query arg, session, authenticated user preference, or default."""
    supported = get_supported_codes()
    req_lang = request.args.get("lang")
    if req_lang and req_lang in supported:
        session["lang"] = req_lang
        return req_lang

    sess_lang = session.get("lang")
    if sess_lang and sess_lang in supported:
        return sess_lang

    if current_user and getattr(current_user, "is_authenticated", False):
        pref = getattr(current_user, "preferred_language", None)
        if pref and pref in supported:
            session["lang"] = pref
            return pref

    return current_app.config.get("DEFAULT_LANGUAGE", "en")


def _lookup_key(data: dict, key: str):
    if key in data:
        return data[key]
    parts = key.split(".")
    node = data
    for p in parts:
        if isinstance(node, dict) and p in node:
            node = node[p]
        else:
            return None
    return node if isinstance(node, str) else None


def translate(key: str, lang: str | None = None, **kwargs) -> str:
    """Translate a key with automatic fallback to English and never expose raw missing placeholders."""
    active_lang = lang or get_current_language()
    tdir = _translations_dir()

    val = None
    lang_file = tdir / f"{active_lang}.json"
    if lang_file.exists():
        val = _lookup_key(_load_json_cached(str(lang_file)), key)

    if val is None:
        en_file = tdir / "en.json"
        val = _lookup_key(_load_json_cached(str(en_file)), key)

    if val is None:
        val = key

    if kwargs and isinstance(val, str):
        try:
            val = val.format(**kwargs)
        except Exception:
            pass
    return val
