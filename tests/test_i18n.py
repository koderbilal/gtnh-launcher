"""Translations: both languages present and consistent, and every key used in the code exists."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from gtnh_launcher import i18n
from gtnh_launcher.i18n import STRINGS

PACKAGE = Path(i18n.__file__).parent


def test_every_entry_has_both_languages_with_matching_placeholders():
    placeholder = re.compile(r"\{(\w+)\}")
    for key, (tr, en) in STRINGS.items():
        assert tr.strip() and en.strip(), key
        assert set(placeholder.findall(tr)) == set(placeholder.findall(en)), f"placeholders differ in {key}"


def test_every_literal_key_used_in_the_code_exists():
    used: dict[str, str] = {}
    for path in PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "t" and node.args:
                arg = node.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    used[arg.value] = path.name
            if isinstance(node, ast.Assign) and any(getattr(x, "id", "") == "title_key" for x in node.targets):
                if isinstance(node.value, ast.Constant) and node.value.value:
                    used[node.value.value] = path.name
    missing = {k: f for k, f in used.items() if k not in STRINGS}
    assert not missing, missing


def test_language_detection(monkeypatch):
    for var in ("GTNH_LANG", "LC_ALL", "LC_MESSAGES", "LANGUAGE", "LANG"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("LANG", "tr_TR.UTF-8")
    assert i18n.detect_language() == "tr"
    monkeypatch.setenv("LANGUAGE", "en:tr")
    assert i18n.detect_language() == "en"
    monkeypatch.setenv("GTNH_LANG", "tr")  # the explicit override wins over everything else
    assert i18n.detect_language() == "tr"


def test_t_formats_and_reports_unknown_keys():
    i18n.set_language("tr")
    assert i18n.t("launching", name="X") == "X başlatılıyor…"
    i18n.set_language("en")
    assert i18n.t("launching", name="X") == "Launching X…"
    assert i18n.t("no-such-key") == "no-such-key" and "no-such-key" in i18n.missing_keys()
