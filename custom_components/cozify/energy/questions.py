"""Questions to the user: a repair to answer, and optionally a phone notification with the answers as buttons.

Two kinds of question, with the same answers on every screen:

* "Is this measured device the same as this appliance?" (same, different, not sure), a fixable repair.
* "What was this event?" (the two best guesses and "Something else"), only on the phone.

The phone is off unless the user picks a ``notify.mobile_app_*`` service under Configure (Devices that help).
The notification carries names of appliances the user chose and times, nothing else. At most MAX_PER_HOUR
questions go to the phone in an hour.
"""
from __future__ import annotations

import logging
import time
import uuid
from functools import partial
from typing import Any

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir, translation
from homeassistant.util import slugify

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

ASK_PHONE = "ask_phone"             # option: the notify service of the phone (mobile_app_...), empty = off
MAX_PER_HOUR = 4
PREFIX = "COZIFY"
ACTION_EVENT = "mobile_app_notification_action"
ANSWERS = ("same", "different", "not_sure")
_STORE = "questions"
SAME_ISSUE = "same_appliance"
NAME_ISSUE = "name_event"           # only its texts are used (the notification)


def _state(hass: HomeAssistant) -> dict[str, Any]:
    return hass.data.setdefault(DOMAIN, {}).setdefault(_STORE, {"pending": {}, "sent": [], "unsub": None})


def phone_service(options: dict) -> str:
    """The notify service the user chose for questions ("" = none)."""
    name = (options.get(ASK_PHONE) or "").removeprefix("notify.")
    return name if name.startswith("mobile_app_") else ""


async def _texts(hass: HomeAssistant, issue: str) -> dict[str, str]:
    """The texts of a question in the user's language, English where one is missing."""
    out: dict[str, str] = {}
    for language in ("en", hass.config.language):
        got = await translation.async_get_translations(hass, language, "issues", {DOMAIN})
        prefix = f"component.{DOMAIN}.issues.{issue}."
        out.update({k.removeprefix(prefix): v for k, v in got.items() if k.startswith(prefix)})
    return out


def _allowed(hass: HomeAssistant) -> bool:
    sent = _state(hass)["sent"]
    sent[:] = [t for t in sent if time.time() - t < 3600]
    if len(sent) >= MAX_PER_HOUR:
        return False
    sent.append(time.time())
    return True


async def _send(hass: HomeAssistant, service: str, title: str, message: str, tag: str,
                actions: list[dict[str, str]]) -> None:
    try:
        await hass.services.async_call("notify", service, {
            "title": title, "message": message, "data": {"tag": tag, "actions": actions}}, blocking=False)
    except Exception as err:                                       # a phone that is away must not stop the learning
        _LOGGER.debug("The question could not be sent to the phone: %s", err)


def _token(hass: HomeAssistant, question: dict[str, Any]) -> str:
    token = uuid.uuid4().hex[:8]
    pending = _state(hass)["pending"]
    if len(pending) > 50:
        pending.pop(next(iter(pending)))
    pending[token] = question
    return token


@callback
def async_ask_same(hass: HomeAssistant, rt, device: str, appliance: str, when: str, last: str) -> None:
    """A repair with the three answers, and the same on the phone."""
    entry_id = rt.entry.entry_id
    placeholders = {"device": device, "appliance": appliance, "when": when or "-", "last": last or "-"}
    issue_id = f"same_{entry_id}_{slugify(device)}"
    ir.async_create_issue(
        hass, DOMAIN, issue_id, is_fixable=True, severity=ir.IssueSeverity.WARNING,
        translation_key=SAME_ISSUE, translation_placeholders=placeholders,
        data={"entry_id": entry_id, "device": device, "appliance": appliance})
    if service := phone_service(rt.entry.options):
        hass.async_create_task(_phone_same(hass, service, entry_id, device, appliance, placeholders))


async def _phone_same(hass: HomeAssistant, service: str, entry_id: str, device: str, appliance: str,
                      placeholders: dict[str, str]) -> None:
    if not _allowed(hass):
        return
    texts = await _texts(hass, SAME_ISSUE)
    token = _token(hass, {"kind": "same", "entry_id": entry_id, "device": device, "appliance": appliance})
    actions = [{"action": f"{PREFIX}_{token}_{answer}", "title": texts.get(f"fix_flow.step.init.menu_options.{answer}", answer)}
               for answer in ANSWERS]
    await _send(hass, service, texts.get("title", "").format(**placeholders),
                texts.get("description", "").format(**placeholders), f"cozify_same_{token}", actions)


@callback
def async_ask_name(hass: HomeAssistant, rt, payload: dict) -> None:
    """An event nobody could name, to the phone with the two best guesses (never a repair: events are many)."""
    service = phone_service(rt.entry.options)
    if not service or not payload.get("cycle_id"):
        return
    names = [a["name"] for a in payload.get("alternatives", []) if a.get("name")][:2]
    if not names:
        return
    hass.async_create_task(_phone_name(hass, service, rt.entry.entry_id, payload, names))


async def _phone_name(hass: HomeAssistant, service: str, entry_id: str, payload: dict, names: list[str]) -> None:
    if not _allowed(hass):
        return
    texts = await _texts(hass, NAME_ISSUE)
    token = _token(hass, {"kind": "name", "entry_id": entry_id, "cycle_id": payload["cycle_id"], "names": names})
    placeholders = {"power": f"{payload['power_w'] / 1000:.1f}".replace(".0", ""), "seconds": str(payload.get("duration_s", 0))}
    actions = [{"action": f"{PREFIX}_{token}_{i}", "title": name} for i, name in enumerate(names)]
    actions.append({"action": "URI", "title": texts.get("fix_flow.step.init.menu_options.other", "Other"), "uri": "/"})
    await _send(hass, service, texts.get("title", "").format(**placeholders),
                texts.get("description", "").format(**placeholders), f"cozify_name_{token}", actions)


def _runtime(hass: HomeAssistant, entry_id: str):
    from .learning import get
    from .nilm_runtime import NilmRuntime
    rt = getattr(getattr(get(hass, entry_id), "runtime_data", None), "nilm", None)
    return rt if isinstance(rt, NilmRuntime) else None


async def async_answer(hass: HomeAssistant, question: dict[str, Any], key: str) -> bool:
    """Apply an answer. False when the question or the meter is no longer there."""
    rt = _runtime(hass, question.get("entry_id", ""))
    if rt is None:
        return False
    if question["kind"] == "same" and key in ANSWERS:
        await rt.async_answer_same(question["device"], question["appliance"], key)
        return True
    if question["kind"] == "name" and key.isdigit() and int(key) < len(question["names"]):
        await rt.async_name_event(question["cycle_id"], question["names"][int(key)])
        return True
    return False


async def _on_action(hass: HomeAssistant, event: Event) -> None:
    parts = str(event.data.get("action", "")).split("_", 2)       # not_sure has an underscore
    if len(parts) != 3 or parts[0] != PREFIX:
        return
    question = _state(hass)["pending"].get(parts[1])
    if question is None:
        return
    try:
        if await async_answer(hass, question, parts[2]):
            _state(hass)["pending"].pop(parts[1], None)
    except Exception as err:                                       # an answer that fails is logged, not raised
        _LOGGER.warning("The answer from the phone could not be applied: %s", err)


@callback
def async_setup(hass: HomeAssistant) -> None:
    """Listen for the buttons of the notifications (once)."""
    state = _state(hass)
    if state["unsub"] is None:
        state["unsub"] = hass.bus.async_listen(ACTION_EVENT, partial(_on_action, hass))
