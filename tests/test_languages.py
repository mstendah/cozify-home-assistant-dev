"""Every text in English, Swedish and Finnish, in the integration and in both dashboards; the note about
support where people look."""
import json
import re
from pathlib import Path

import pytest

BASE = Path(__file__).parent.parent / "custom_components" / "cozify"
SUPPORT = {"en": "Cozify supports this integration on a best-effort basis", "sv": "Cozify stöder den här integrationen i mån av möjlighet",
           "fi": "Cozify tukee tätä integraatiota mahdollisuuksien mukaan"}
STRATEGIES = {"cozify-han-strategy.js": 200, "cozify-energy-strategy.js": 60, "cozify-hub-strategy.js": 80}


def _flat(d, prefix=""):
    out = {}
    for k, v in d.items():
        out.update(_flat(v, f"{prefix}{k}.") if isinstance(v, dict) else {f"{prefix}{k}": v})
    return out


def test_every_text_exists_in_all_three_languages_with_the_same_placeholders():
    base = _flat(json.loads((BASE / "strings.json").read_text(encoding="utf-8")))
    for lang in ("en", "sv", "fi"):
        got = _flat(json.loads((BASE / "translations" / f"{lang}.json").read_text(encoding="utf-8")))
        assert set(got) == set(base), lang
        assert not [k for k, v in got.items() if not str(v).strip()], lang
        for key, text in base.items():
            assert set(re.findall(r"\{(\w+)\}", str(got[key]))) == set(re.findall(r"\{(\w+)\}", str(text))), (lang, key)
    assert _flat(json.loads((BASE / "translations" / "en.json").read_text(encoding="utf-8"))) == base


@pytest.mark.parametrize(("name", "least"), STRATEGIES.items())
def test_every_dashboard_text_exists_in_all_three_languages(name, least):
    js = (BASE / "frontend" / name).read_text(encoding="utf-8")
    keys = {}
    for lang in ("en", "sv", "fi"):
        start = js.index(f"\n  {lang}: {{")
        keys[lang] = set(re.findall(r"(?:^|[\s,{])([a-z_0-9]+): [\"`]", js[start:js.index("\n  },", start)]))
    assert keys["en"] == keys["sv"] == keys["fi"] and len(keys["en"]) > least


def test_the_product_names_are_never_translated():
    for lang in ("en", "sv", "fi"):
        d = json.loads((BASE / "translations" / f"{lang}.json").read_text(encoding="utf-8"))
        menu = d["config"]["step"]["user"]["menu_options"]
        assert (menu["han"], menu["hub"]) == ("Cozify HAN", "Cozify HUB"), lang
        assert "cozify han reader" not in json.dumps(d, ensure_ascii=False).lower(), lang


def test_the_note_about_support_is_shown_where_people_look():
    for lang, words in SUPPORT.items():
        d = json.loads((BASE / "translations" / f"{lang}.json").read_text(encoding="utf-8"))
        steps = d["options"]["step"]
        for text in (d["config"]["step"]["user"]["description"], steps["init"]["description"],
                     steps["report"]["description"], steps["han_report"]["description"]):
            assert words in text and "'" not in text, lang
    for name in STRATEGIES:
        js = (BASE / "frontend" / name).read_text(encoding="utf-8")
        assert all(words in js for words in SUPPORT.values()) and 'T(l, "disclaimer")' in js, name
    readme = (BASE.parent.parent / "README.md").read_text(encoding="utf-8")
    assert SUPPORT["en"] in readme and "open to the community" in readme
