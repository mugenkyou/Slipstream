"""Local evidence only. A changed screen alone cannot certify a task."""
from __future__ import annotations

import re


def controls(snap):
    return snap.inventory or snap.elements


def candidates(snap, target):
    return [e for e in controls(snap) if (e.type, e.name) == (target.type, target.name)]


def contextual_match(snap, target, goal):
    """For repeated labels require a unique preceding row/section clue in the request."""
    matches = candidates(snap, target)
    if len(matches) == 1:
        return True
    words = set(re.findall(r"\w{3,}", goal.casefold())) - set(target.name.casefold().split())
    hits, context = [], set()
    for e in controls(snap):
        if e.type == "text":
            context.update(re.findall(r"\w{3,}", e.name.casefold()))
        elif e in matches:
            if words & context:
                hits.append(e)
            context.clear()
    return hits == [target]


def locate(snap, target):
    matches = candidates(snap, target)
    if target.automation_id:
        matches = [e for e in matches if e.automation_id == target.automation_id]
    if len(matches) > 1:
        matches = [e for e in matches if (e.x, e.y) == (target.x, target.y)]
    return matches[0] if len(matches) == 1 else None


def inserted(old, new, text, replace=False):
    if new is None or not text:
        return False
    old, new, text = (v.replace("\r\n", "\n").replace("\r", "\n") for v in (old or "", new, text))
    if new == old:
        return False
    if replace or not old:
        return new == text
    # The existing text must survive intact on either side of the insertion.
    return len(new) == len(old) + len(text) and any(
        new == old[:i] + text + old[i:] for i in range(len(old) + 1))


def effect(kind, before, after, target=None, text="", replace=False, expected=""):
    if not before or not after or not after.hwnd or after.partial:
        return False, "incomplete observation"
    same = before.hwnd == after.hwnd
    current = locate(after, target) if same and target else None
    if kind in ("click", "key") and same and before.window.startswith("*") and after.window == before.window[1:]:
        return True, "the window no longer shows unsaved changes"
    if kind == "type":
        ok = bool(current and not current.password and inserted(target.value, current.value, text, replace))
        return ok, "the field shows the text" if ok else "the field does NOT show the expected edit"
    if kind == "click" and same and target and target.type == "listitem" and target.name:
        boxes = [e for e in controls(before) if e.type == "combobox" and e.focused and not e.password]
        if len(boxes) == 1 and boxes[0].value is not None and boxes[0].value != target.name:
            box = locate(after, boxes[0])
            if box and not box.password and box.value == target.name:
                return True, "focused dropdown now shows the chosen option"
    if kind in ("click", "right_click") and same:
        if any(e.type == "menuitem" and not candidates(before, e) for e in controls(after)):
            return True, "a menu opened"
    if kind == "click" and target and target.checked is not None:
        if target.type == "tabitem" and same and not (current and current.checked):
            if any(e.type == "edit" and e.enabled and not e.password and not candidates(before, e)
                   for e in controls(after)):
                return False, "new edit field visible, selection unknown. Continue in the requested field without repeating the tab"
        ok = bool(current and current.checked is not None and current.checked != target.checked)
        return ok, "selection changed" if ok else "selection change not confirmed"
    if same and before.window == "Calculator" and kind in ("click", "key"):
        def display(snap):
            return next((e.name for e in controls(snap) if e.name.startswith("Display is ")), None)
        if display(before) and display(after) and display(before) != display(after):
            return True, "calculator display changed"
    if kind == "click" and target and target.type == "combobox" and current:
        if current.value != target.value or any(e.type == "listitem" and e not in controls(before) for e in controls(after)):
            return True, "dropdown value or visible choices changed"
    if kind == "click" and target and target.type == "button" and target.name.casefold() == "cancel":
        if before.owner and after.hwnd == before.owner:
            return True, "dialog returned to its owner"
    if kind == "scroll" and same:
        for e in before.elements:
            now = locate(after, e)
            if now and now.y != e.y:
                return True, "a visible item moved"
    if kind == "open":
        ok = bool(text and text.casefold() in after.window.casefold() and
                  any(e.enabled and e.type not in ("text", "document") for e in after.elements))
        return ok, "app controls visible" if ok else "app readiness not confirmed"
    if kind == "key" and text.lower() in ("ctrl+tab", "ctrl+shift+tab", "ctrl+t") and same:
        def selected(view):
            return [(e.name, e.automation_id) for e in controls(view) if e.type == "tabitem" and e.checked]
        if selected(after) and selected(after) != selected(before):
            return True, "a different tab is selected"
    if kind == "key" and text.lower() in ("tab", "shift+tab") and same:
        if any(e.focused and not e.password and e not in before.elements for e in after.elements):
            return True, "focus moved"
    if expected and (same or after.owner == before.hwnd or before.owner == after.hwnd):
        def visible(snap):
            return any(expected.casefold() == v.casefold() for e in controls(snap)
                       for v in (e.name, e.value or "") if not e.password)
        if not visible(before) and visible(after):
            return True, "expected label or value appeared"
    return False, "no target-specific effect confirmed"


def outcome(sent, confirmed):
    return "done" if sent and confirmed else "unconfirmed" if sent else "failed"
