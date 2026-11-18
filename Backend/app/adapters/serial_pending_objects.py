# -*- coding: utf-8 -*-
'''
E312: pending objects for a dem_serial ask-back reply.

A turn that only supplies the slot asked for in the previous turn
carries no object of its own. This pure helper decides whether the
objects of that previous turn may be reused for this turn, reading
only the previous turn record and this turn frame. It reads no
question sentence and no slot value beyond the frame fields named
in _SLOT_TO_FRAME_FIELD.

Restore needs all of:
(a) the previous record is a dict whose question_type is ask_back;
(b) its tool is this turn tool;
(c) its asked_back_missing list is not empty;
(d) it carries doi_tuong objects;
(e) this turn frame carries no doi_tuong of its own, so a newly
    named object is never overwritten;
(f) this turn frame carries at least one slot that was asked for,
    which shows this turn answers the ask-back instead of opening
    a new question with the same tool. One asked slot answered is
    enough when several were asked.

Slot to frame field, declared in one place only:
- khung_gio -> frame thoi_gian, non-empty;
- factory -> frame nha_may_nguyen_van, non-empty. That is the only
  factory field ticket_adapter._build_frame writes on the frame;
  the factory code itself travels in the args factory entry,
  outside the frame this helper reads;
- may -> no frame field. The E201-1 rule for this slot stays as
  it is: a turn answering a pending machine ask-back restores
  the objects with no extra frame check.

A slot outside the mapping answers nothing. Only dict objects
are kept, copied, so the caller may change the result freely.
'''

from typing import Any, Dict, List, Optional

__all__ = ['pending_objects']

_SLOT_TO_FRAME_FIELD = {
    'khung_gio': 'thoi_gian',
    'factory': 'nha_may_nguyen_van',
}

_MAY_SLOT = 'may'


def _is_filled(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set)):
        return any(_is_filled(item) for item in value)
    if isinstance(value, dict):
        return bool(value)
    return bool(value)


def _slot_answered(slot: str, frame: Dict[str, Any]) -> bool:
    if slot == _MAY_SLOT:
        return True
    field = _SLOT_TO_FRAME_FIELD.get(slot)
    if field is None:
        return False
    return _is_filled(frame.get(field))


def pending_objects(prev_record: Any, tool: Any, frame: Any) -> Optional[List[Dict[str, Any]]]:
    if not isinstance(prev_record, dict):
        return None
    if prev_record.get('question_type') != 'ask_back':
        return None
    if str(prev_record.get('tool') or '') != str(tool or ''):
        return None
    missing = prev_record.get('asked_back_missing')
    if isinstance(missing, str):
        missing = [missing]
    if not isinstance(missing, (list, tuple)) or not missing:
        return None
    slots = [str(item).strip() for item in missing if str(item).strip()]
    if not slots:
        return None
    objects = prev_record.get('doi_tuong')
    if not isinstance(objects, (list, tuple)) or not objects:
        return None
    frame_dict = frame if isinstance(frame, dict) else {}
    if frame_dict.get('doi_tuong'):
        return None
    if not any(_slot_answered(slot, frame_dict) for slot in slots):
        return None
    kept = [dict(item) for item in objects if isinstance(item, dict)]
    return kept or None
