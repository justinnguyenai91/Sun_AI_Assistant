# -*- coding: utf-8 -*-
"""Build replay chains from earlier turns of the same conversation.

Each target turn replays with every earlier turn of its own conversation
as warm-up turns, followed by the target itself as the scored turn.
Only the standard library is used. Turn text is never read: turns are
copied as-is and only the ``khoi_dong`` flag is set.

Run: python Tools/context_chains.py <fixture.json> <ids.txt> <out.json>
     [--max-turns N]
The ids file written next to the output (``out.json`` -> ``out.ids``)
lists, one per line, the turn ids in run order.
"""
import argparse
import json
import sys
from datetime import datetime

_TIME_FORMAT = '%Y-%m-%d %H:%M:%S'


def _parse_time(value):
    try:
        return datetime.strptime(value, _TIME_FORMAT)
    except (TypeError, ValueError):
        return None


def _ids_path(out_path):
    if out_path.endswith('.json'):
        return out_path[:-len('.json')] + '.ids'
    return out_path + '.ids'


def build_chains(luot, target_ids, max_turns=None):
    """Return {'luot': [...], 'bao_cao': {...}} for the given targets."""
    if max_turns is not None and max_turns < 1:
        raise ValueError('max_turns must be at least 1')
    targets = []
    for target_id in target_ids:
        if target_id not in targets:
            targets.append(target_id)
    by_id = {}
    for index, turn in enumerate(luot):
        by_id.setdefault(turn['id'], (index, turn))
    missing = [t for t in targets if t not in by_id]
    found = [t for t in targets if t in by_id]
    # Conversations in file order; out-of-order times are reported.
    groups = {}
    order = []
    out_of_order = []
    for index, turn in enumerate(luot):
        conv = turn['hoi_thoai']
        if conv not in groups:
            groups[conv] = []
            order.append(conv)
        groups[conv].append((index, turn, _parse_time(turn['thoi_diem_vn'])))
    for conv in order:
        prev = None
        for _, _, moment in groups[conv]:
            if moment is not None and prev is not None and moment < prev:
                out_of_order.append(conv)
                break
            if moment is not None:
                prev = moment
    # One chain per conversation, in first-target order.
    conv_targets = {}
    for target_id in found:
        conv = by_id[target_id][1]['hoi_thoai']
        conv_targets.setdefault(conv, set()).add(target_id)
    chain_order = []
    for target_id in found:
        conv = by_id[target_id][1]['hoi_thoai']
        if conv not in chain_order:
            chain_order.append(conv)
    out_turns = []
    trimmed = {}
    scored = 0
    for conv in chain_order:
        wanted = conv_targets[conv]
        ordered = sorted(groups[conv],
                         key=lambda item: (item[2] is None, item[2] or datetime.min, item[0]))
        last = max(i for i, (_, turn, _) in enumerate(ordered) if turn['id'] in wanted)
        chain = [turn for _, turn, _ in ordered[:last + 1]]
        if max_turns is not None and len(chain) > max_turns:
            drop = len(chain) - max_turns
            kept = []
            removed = 0
            for turn in chain:
                if removed < drop and turn['id'] not in wanted:
                    removed += 1
                    continue
                kept.append(turn)
            # Targets are never dropped, so the chain may stay over the
            # limit when it holds more targets than max_turns allows.
            if removed:
                trimmed[conv] = removed
            chain = kept
        for turn in chain:
            copied = dict(turn)
            copied['khoi_dong'] = turn['id'] not in wanted
            if not copied['khoi_dong']:
                scored += 1
            out_turns.append(copied)
    report = {
        'so_chuoi': len(chain_order),
        'so_luot_chay': len(out_turns),
        'so_luot_cham': scored,
        'thieu': missing,
        'bi_cat': trimmed,
        'thu_tu_lech': out_of_order,
    }
    return {'luot': out_turns, 'bao_cao': report}


def main(argv=None):
    parser = argparse.ArgumentParser(description='Build replay chains.')
    parser.add_argument('fixture')
    parser.add_argument('ids_file')
    parser.add_argument('out_file')
    parser.add_argument('--max-turns', type=int, default=None)
    args = parser.parse_args(argv)
    if args.max_turns is not None and args.max_turns < 1:
        parser.error('--max-turns must be at least 1')
    with open(args.fixture, encoding='utf-8') as handle:
        data = json.load(handle)
    turns = data['luot'] if isinstance(data, dict) else data
    with open(args.ids_file, encoding='utf-8') as handle:
        target_ids = []
        for line in handle:
            target_id = line.strip()
            if target_id and target_id not in target_ids:
                target_ids.append(target_id)
    result = build_chains(turns, target_ids, args.max_turns)
    with open(args.out_file, 'w', encoding='utf-8') as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
    with open(_ids_path(args.out_file), 'w', encoding='utf-8') as handle:
        for turn in result['luot']:
            handle.write(turn['id'] + '\n')
    for conv, count in result['bao_cao']['bi_cat'].items():
        print('warning: trimmed %d turn(s) from conversation %s' % (count, conv), file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
