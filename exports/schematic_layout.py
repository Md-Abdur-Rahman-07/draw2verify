"""Schematic layout ported from ui/static/schematic.js (pure data, no drawing).

Same deterministic rule: ground rail at the bottom, non-ground nodes left
to right by breadth-first walk from the source's positive node, components
between non-ground nodes on the top line (extras as arcs above), drops to
ground drawn vertically. layout() mirrors the browser plan; drawing_items()
mirrors draw() as primitives (lines, circles, symbols, texts) in the same
SVG-like coordinate space (y grows downward). consumers map coordinates.
"""
import math

PREFIX = {'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'µ': 1e-6, 'μ': 1e-6,
          'm': 1e-3, 'k': 1e3, 'K': 1e3, 'M': 1e6, 'G': 1e9}
ENG = {-12: 'p', -9: 'n', -6: 'µ', -3: 'm', 0: '',
       3: 'k', 6: 'M', 9: 'G'}
BASE_UNIT = {'resistor': 'Ohm', 'capacitor': 'F', 'inductor': 'H',
             'voltage_source': 'V', 'current_source': 'A'}
PRETTY_TYPE = {'resistor': 'resistor', 'capacitor': 'capacitor',
               'inductor': 'inductor', 'diode': 'diode', 'led': 'LED',
               'voltage_source': 'voltage source',
               'current_source': 'current source'}

MLEFT = 110
LANE = 96
SYM_DY = 115
TOP_GAP = 150


def terms(comp):
    nodes = comp.get('nodes') if isinstance(comp, dict) else None
    if isinstance(nodes, list) and len(nodes) == 2:
        return [nodes[0], nodes[1]]
    return [None, None]


def base_value(comp):
    """Base-unit value from {type, value, unit}; None when unknown."""
    if not isinstance(comp, dict):
        return None
    value = comp.get('value')
    if (not isinstance(value, (int, float))
            or isinstance(value, bool) or not math.isfinite(value)):
        return None
    unit = comp.get('unit')
    if not isinstance(unit, str):
        return None
    factor = None
    if comp.get('type') == 'resistor':
        cut = -1
        if unit[-1:] == 'Ω':
            cut = len(unit) - 1
        else:
            lowered = unit.lower()
            for word in ('ohms', 'ohm'):
                if lowered.endswith(word):
                    cut = len(unit) - len(word)
                    break
        if cut < 0:
            return None
        pre = unit[:cut]
        factor = 1.0 if pre == '' else PREFIX.get(pre)
    elif comp.get('type') in BASE_UNIT:
        if not unit:
            return None
        if unit[-1:].upper() != BASE_UNIT[comp['type']]:
            return None
        rest = unit[:-1]
        factor = 1.0 if rest == '' else PREFIX.get(rest)
    else:
        return None
    if not isinstance(factor, (int, float)):
        return None
    return value * factor


def _js_round(number):
    return int(math.floor(number + 0.5))


def _num_text(number):
    if isinstance(number, float) and number.is_integer():
        return str(int(number))
    return repr(number)


def format_value(comp):
    """"10 kOhm", "100 nF", "12 V"; None for diode/led/unknown values."""
    if not isinstance(comp, dict):
        return None
    if comp.get('type') in ('diode', 'led'):
        return None
    base = BASE_UNIT.get(comp.get('type'))
    if not base:
        return None
    value = base_value(comp)
    if value is None:
        return None
    if not value > 0:
        return '0 ' + base
    exp = int(math.floor(math.log(value) / math.log(10) / 3) * 3)
    exp = max(-12, min(9, exp))
    scaled = value / (10.0 ** exp)
    if scaled >= 100:
        num = _js_round(scaled)
    elif scaled >= 10:
        num = _js_round(scaled * 10) / 10.0
    else:
        num = _js_round(scaled * 100) / 100.0
    return '%s %s%s' % (_num_text(num), ENG[exp], base)


def label_for(comp):
    comp = comp if isinstance(comp, dict) else {}
    cid = comp.get('id') or '?'
    sub = format_value(comp)
    if sub is None:
        if isinstance(comp.get('model'), str) and comp.get('model'):
            sub = comp['model']
        elif comp.get('value') is None and comp.get('type') in BASE_UNIT:
            sub = '? ' + BASE_UNIT[comp['type']]
        else:
            sub = PRETTY_TYPE.get(comp.get('type')) or '?'
    return {'id': cid, 'sub': sub}


def origin_tag(comp):
    if not isinstance(comp, dict):
        return None
    if comp.get('origin') == 'assumed':
        return 'assumed'
    if comp.get('origin') == 'user_supplied':
        return 'user value'
    return None


def layout(graph):
    """Deterministic layout plan. Never raises on dict input."""
    graph = graph if isinstance(graph, dict) else {}
    nodes = graph.get('nodes')
    nodes = nodes if isinstance(nodes, list) else []
    comps = graph.get('components')
    comps = comps if isinstance(comps, list) else []
    declared = []
    index_of = {}
    for node in nodes:
        if (isinstance(node, dict) and isinstance(node.get('id'), str)
                and node['id'] not in index_of):
            index_of[node['id']] = len(declared)
            declared.append(node['id'])
    labels = {}
    for node in nodes:
        if (not isinstance(node, dict)
                or not isinstance(node.get('id'), str)
                or node['id'] not in index_of):
            continue
        raw = node.get('labels')
        labs = [label for label in raw
                if isinstance(label, str) and label] \
            if isinstance(raw, list) else []
        labels[node['id']] = ', '.join(labs) if labs else node['id']
    ground = graph.get('ground_node')
    if not (isinstance(ground, str) and ground in index_of):
        ground = None

    adj = {nid: [] for nid in declared}
    for comp in comps:
        first, second = terms(comp)
        if (isinstance(first, str) and isinstance(second, str)
                and first in index_of and second in index_of
                and first != second):
            adj[first].append(second)
            adj[second].append(first)
    for nid in adj:
        seen = set()
        unique = []
        for peer in adj[nid]:
            if peer not in seen:
                seen.add(peer)
                unique.append(peer)
        adj[nid] = sorted(unique, key=index_of.__getitem__)

    start = None
    for comp in comps:
        if not isinstance(comp, dict) or comp.get('type') not in (
                'voltage_source', 'current_source'):
            continue
        positive = terms(comp)[0]
        if (isinstance(positive, str) and positive in index_of
                and positive != ground):
            start = positive
            break
    if not start:
        rest = [nid for nid in declared if nid != ground]
        start = rest[0] if rest else (declared[0] if declared else None)
    order = []
    seen = set()
    if start:
        queue = [start]
        seen.add(start)
        while queue:
            nid = queue.pop(0)
            if nid != ground:
                order.append(nid)
            for peer in adj.get(nid, []):
                if peer not in seen:
                    seen.add(peer)
                    queue.append(peer)
    for nid in declared:
        if nid != ground and nid not in seen:
            seen.add(nid)
            order.append(nid)

    tops, drops, rail, stubs, unplaced = [], [], [], [], []
    for comp in comps:
        if not isinstance(comp, dict):
            unplaced.append({'comp': comp, 'reason': 'invalid entry'})
            continue
        first, second = terms(comp)
        bad_first = first is not None and not (
            isinstance(first, str) and first in index_of)
        bad_second = second is not None and not (
            isinstance(second, str) and second in index_of)
        if bad_first or bad_second:
            unplaced.append({'comp': comp, 'reason': 'unknown node'})
            continue
        if first is None and second is None:
            unplaced.append({'comp': comp, 'reason': 'no connections'})
            continue
        if first is None or second is None:
            stubs.append({'comp': comp,
                          'node': second if first is None else first})
            continue
        first_ground = first == ground
        second_ground = second == ground
        if first_ground and second_ground:
            rail.append({'comp': comp})
        elif first_ground or second_ground:
            drops.append({'comp': comp,
                          'node': second if first_ground else first})
        else:
            tops.append({'comp': comp, 'a': first, 'b': second, 'level': 0})

    pair_count = {}
    for top in tops:
        key = tuple(sorted([top['a'], top['b']]))
        top['level'] = pair_count.get(key, 0)
        pair_count[key] = top['level'] + 1
    max_level = max([t['level'] for t in tops] or [0])

    lanes = {nid: [] for nid in order}
    for drop in drops:
        lanes[drop['node']].append({'kind': 'drop', 'item': drop})
    ground_stubs = []
    for stub in stubs:
        if stub['node'] == ground:
            ground_stubs.append(stub)
        else:
            lanes[stub['node']].append({'kind': 'stub', 'item': stub})

    gaps = []
    for nid in order:
        need = TOP_GAP
        extra = (len(lanes[nid]) - 1) * LANE + 170
        gaps.append(max(need, extra))
    pos = {}
    cursor = MLEFT
    for index, nid in enumerate(order):
        pos[nid] = cursor
        cursor += gaps[index]
    ytop = 100 + max_level * 56
    ygnd = ytop + 230

    def lane_x(nid, lane):
        return pos[nid] + lane * LANE

    max_x = MLEFT + 300
    for nid in order:
        right = pos[nid] + (len(lanes[nid]) - 1) * LANE + 150
        max_x = max(max_x, right)
    for index, entry in enumerate(rail):
        entry['x'] = MLEFT + index * 130
        max_x = max(max_x, entry['x'] + 120)
    for index, entry in enumerate(ground_stubs):
        entry['x'] = MLEFT + index * 130
        max_x = max(max_x, entry['x'] + 120)

    stub_bottom = ygnd + 175 if ground_stubs else ygnd
    bottom = max(ygnd + 30, stub_bottom)
    caption_y = bottom + 48
    return {
        'version': graph.get('version'),
        'order': order, 'X': pos, 'YTOP': ytop, 'YGND': ygnd,
        'SYM_DY': SYM_DY, 'labels': labels, 'ground': ground,
        'lane_x': lane_x, 'lanes': lanes, 'tops': tops, 'drops': drops,
        'rail': rail, 'stubs': stubs, 'ground_stubs': ground_stubs,
        'unplaced': unplaced, 'width': int(math.ceil(max_x + 40)),
        'stub_bottom': stub_bottom, 'captionY': caption_y,
        'height': int(math.ceil(caption_y + 26 + len(unplaced) * 18 + 12)),
    }


def _label_items(items, x, y, anchor, label, tags):
    items.append({'k': 'text', 'p': [x, y], 'a': anchor,
                  't': label['id'], 's': 'id'})
    items.append({'k': 'text', 'p': [x, y + 15], 'a': anchor,
                  't': label['sub'], 's': 'sub'})
    for index, tag in enumerate(tags):
        items.append({'k': 'text', 'p': [x, y + 30 + index * 15],
                      'a': anchor, 't': tag, 's': 'tag'})


def _tags_for(comp):
    tags = []
    tag = origin_tag(comp)
    if tag:
        tags.append(tag)
    return tags


def drawing_items(plan):
    """Primitive items mirroring draw(): lines, circles, symbols, texts."""
    items = []
    pos = plan['X']
    ytop = plan['YTOP']
    ygnd = plan['YGND']
    width = plan['width']
    if plan['order'] or plan['rail'] or plan['ground_stubs'] \
            or plan['drops']:
        items.append({'k': 'line', 'p': [30, ygnd, width - 20, ygnd],
                      's': 'wire'})
    for nid in plan['order']:
        items.append({'k': 'circle', 'c': [pos[nid], ytop], 'r': 4.5,
                      's': 'dot'})
        items.append({'k': 'text', 'p': [pos[nid] - 9, ytop + 22],
                      'a': 'end', 't': plan['labels'][nid], 's': 'node'})
    for top in plan['tops']:
        comp = top['comp']
        tags = _tags_for(comp)
        label = label_for(comp)
        xa, xb = pos[top['a']], pos[top['b']]
        first = terms(comp)[0]
        if top['a'] == top['b'] or top['level'] > 0:
            rise = (top['level'] + 1) * 56 if top['a'] == top['b'] \
                else top['level'] * 56
            ay = ytop - rise
            left, right = min(xa, xb), max(xa, xb)
            if top['a'] == top['b']:
                left, right = xa - 22, xa + 22
            cx, cy = (left + right) / 2, ay
            left_first = (xa <= xb) if first == top['a'] else (xb < xa)
            if top['a'] == top['b']:
                left_first = True
            rot = 0 if left_first else 180
            items.append({'k': 'line', 'p': [xa, ytop, xa, ay],
                          's': 'wire'})
            items.append({'k': 'line', 'p': [xa, ay, cx - 36, ay],
                          's': 'wire'})
            items.append({'k': 'line', 'p': [cx + 36, ay, xb, ay],
                          's': 'wire'})
            items.append({'k': 'line', 'p': [xb, ay, xb, ytop],
                          's': 'wire'})
            items.append({'k': 'symbol', 't': comp.get('type'),
                          'c': [cx, cy], 'rot': rot,
                          'frame': origin_tag(comp) is not None})
            _label_items(items, cx, cy - 34, 'middle', label, tags)
        else:
            cx, cy = (xa + xb) / 2, ytop
            low, high = min(xa, xb), max(xa, xb)
            first_at_low = (xa <= xb) if first == top['a'] else (xb < xa)
            rot = 0 if first_at_low else 180
            items.append({'k': 'line', 'p': [low, ytop, cx - 36, ytop],
                          's': 'wire'})
            items.append({'k': 'line', 'p': [cx + 36, ytop, high, ytop],
                          's': 'wire'})
            items.append({'k': 'symbol', 't': comp.get('type'),
                          'c': [cx, cy], 'rot': rot,
                          'frame': origin_tag(comp) is not None})
            items.append({'k': 'text', 'p': [cx, cy - 34], 'a': 'middle',
                          't': label['id'], 's': 'id'})
            items.append({'k': 'text', 'p': [cx, cy + 32], 'a': 'middle',
                          't': label['sub'], 's': 'sub'})
            for index, tag in enumerate(tags):
                items.append({'k': 'text', 'p': [cx, cy + 47 + index * 15],
                              'a': 'middle', 't': tag, 's': 'tag'})
        if comp.get('type') == 'voltage_source':
            if rot == 0:
                plus_x, minus_x = cx - 27, cx + 27
            else:
                plus_x, minus_x = cx + 27, cx - 27
            items.append({'k': 'text', 'p': [plus_x, cy - 8],
                          'a': 'middle', 't': '+', 's': 'sub'})
            items.append({'k': 'text', 'p': [minus_x, cy - 8],
                          'a': 'middle', 't': '\u2212', 's': 'sub'})
    for nid in plan['order']:
        for lane, entry in enumerate(plan['lanes'][nid]):
            lx = plan['lane_x'](nid, lane)
            comp = entry['item']['comp']
            tags = _tags_for(comp)
            label = label_for(comp)
            if entry['kind'] == 'drop':
                sy = ytop + plan['SYM_DY']
                rot = 90 if terms(comp)[0] == nid else -90
                if lane > 0:
                    items.append({'k': 'line',
                                  'p': [pos[nid], ytop, lx, ytop],
                                  's': 'wire'})
                items.append({'k': 'line', 'p': [lx, ytop, lx, sy - 36],
                              's': 'wire'})
                items.append({'k': 'line', 'p': [lx, sy + 36, lx, ygnd],
                              's': 'wire'})
                items.append({'k': 'symbol', 't': comp.get('type'),
                              'c': [lx, sy], 'rot': rot,
                              'frame': origin_tag(comp) is not None})
                for half, dy in ((14, 8), (9, 16), (4, 24)):
                    items.append({'k': 'line',
                                  'p': [lx - half, ygnd + dy,
                                        lx + half, ygnd + dy],
                                  's': 'wire'})
                _label_items(items, lx + 14, sy - 8, 'start', label, tags)
                if comp.get('type') == 'voltage_source':
                    top_plus = rot == 90
                    items.append({'k': 'text',
                                  'p': [lx, sy - 24 if top_plus else sy + 32],
                                  'a': 'middle', 't': '+', 's': 'sub'})
                    items.append({'k': 'text',
                                  'p': [lx, sy + 32 if top_plus else sy - 24],
                                  'a': 'middle', 't': '\u2212', 's': 'sub'})
            else:
                qy = ytop + 150
                if lane > 0:
                    items.append({'k': 'line',
                                  'p': [pos[nid], ytop, lx, ytop],
                                  's': 'wire'})
                sy = ytop + 80
                rot = 90 if terms(comp)[0] == nid else -90
                items.append({'k': 'line', 'p': [lx, ytop, lx, sy - 36],
                              's': 'wire'})
                items.append({'k': 'symbol', 't': comp.get('type'),
                              'c': [lx, sy], 'rot': rot,
                              'frame': origin_tag(comp) is not None})
                items.append({'k': 'line', 'p': [lx, sy + 36, lx, qy],
                              's': 'dash'})
                items.append({'k': 'text', 'p': [lx, qy + 16],
                              'a': 'middle', 't': '?', 's': 'sub'})
                _label_items(items, lx + 14, sy - 8, 'start', label, tags)
    for entry in plan['rail']:
        comp = entry['comp']
        items.append({'k': 'symbol', 't': comp.get('type'),
                      'c': [entry['x'], ygnd], 'rot': 0,
                      'frame': origin_tag(comp) is not None})
        _label_items(items, entry['x'], ygnd - 34, 'middle',
                     label_for(comp), _tags_for(comp))
    for entry in plan['ground_stubs']:
        comp = entry['comp']
        sy = ygnd + 66
        rot = -90 if terms(comp)[0] == plan['ground'] else 90
        items.append({'k': 'line',
                      'p': [entry['x'], ygnd, entry['x'], sy - 36],
                      's': 'wire'})
        items.append({'k': 'symbol', 't': comp.get('type'),
                      'c': [entry['x'], sy], 'rot': rot,
                      'frame': origin_tag(comp) is not None})
        items.append({'k': 'line',
                      'p': [entry['x'], sy + 36, entry['x'], sy + 66],
                      's': 'dash'})
        items.append({'k': 'text', 'p': [entry['x'], sy + 82],
                      'a': 'middle', 't': '?', 's': 'sub'})
        _label_items(items, entry['x'] + 14, sy - 8, 'start',
                     label_for(comp), _tags_for(comp))
    if not plan['order'] and not plan['drops'] and not plan['tops'] \
            and not plan['rail'] and not plan['stubs']:
        items.append({'k': 'text', 'p': [40, 60], 'a': 'start',
                      't': 'No parts to draw in this version.', 's': 'sub'})
    version = plan.get('version')
    vtext = '?' if version is None else version
    items.append({'k': 'text', 'p': [30, plan['captionY']], 'a': 'start',
                  't': 'Drawn automatically from graph v%s. '
                      'Layout is schematic, not a copy of your drawing.'
                      % (vtext,), 's': 'muted'})
    for index, entry in enumerate(plan['unplaced']):
        comp = entry.get('comp') if isinstance(entry, dict) else None
        cid = comp.get('id') if isinstance(comp, dict) and comp.get(
            'id') else '?'
        reason = entry.get('reason') if isinstance(entry, dict) else '?'
        items.append({'k': 'text', 'p': [30, plan['captionY'] + 24 + index * 18],
                      'a': 'start',
                      't': 'Not drawn: %s (%s).' % (cid, reason),
                      's': 'muted'})
    return items
