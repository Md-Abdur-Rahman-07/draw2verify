/* Draw2Verify schematic renderer (Milestone 7, step 2).
 * Draws ONLY from the graph JSON: deterministic layout, inline SVG, no
 * libraries. Text via SVG text nodes (textContent), never raw HTML.
 * Pure parts (layout, formatValue) run without a DOM for testing. */
(function () {
'use strict';
var NS = 'http://www.w3.org/2000/svg';
var PREFIX = { p: 1e-12, n: 1e-9, u: 1e-6, '\u00b5': 1e-6, '\u03bc': 1e-6,
  m: 1e-3, k: 1e3, K: 1e3, M: 1e6, G: 1e9 };
var ENG = { '-12': 'p', '-9': 'n', '-6': '\u00b5', '-3': 'm', 0: '',
  3: 'k', 6: 'M', 9: 'G' };
var BASE_UNIT = { resistor: 'Ohm', capacitor: 'F', inductor: 'H',
  voltage_source: 'V', current_source: 'A' };
var PRETTY_TYPE = { resistor: 'resistor', capacitor: 'capacitor',
  inductor: 'inductor', diode: 'diode', led: 'LED',
  voltage_source: 'voltage source', current_source: 'current source' };

function el(name, attrs, text) {
  var e = document.createElementNS(NS, name);
  if (attrs) for (var k in attrs) e.setAttribute(k, attrs[k]);
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
}

function terms(comp) {
  if (comp && Array.isArray(comp.nodes) && comp.nodes.length === 2) {
    return [comp.nodes[0], comp.nodes[1]];
  }
  return [null, null];
}

/* Base-unit value from a stored {type, value, unit}; null when unknown. */
function baseValue(comp) {
  if (!comp || typeof comp.value !== 'number' || !isFinite(comp.value)) {
    return null;
  }
  var unit = comp.unit;
  if (typeof unit !== 'string') return null;
  var factor = null;
  if (comp.type === 'resistor') {
    var cut = -1;
    if (unit.slice(-1) === '\u03a9') cut = unit.length - 1;
    else if (/ohms?$/i.test(unit)) cut = /ohms?$/i.exec(unit).index;
    if (cut < 0) return null;
    var pre = unit.slice(0, cut);
    factor = (pre === '') ? 1 : PREFIX[pre];
  } else if (BASE_UNIT[comp.type]) {
    if (!unit) return null;
    var base = unit.slice(-1);
    if (base.toUpperCase() !== BASE_UNIT[comp.type]) return null;
    var rest = unit.slice(0, -1);
    factor = (rest === '') ? 1 : PREFIX[rest];
  } else {
    return null;
  }
  if (typeof factor !== 'number') return null;
  return comp.value * factor;
}

/* "10 kOhm", "100 nF", "12 V"; null for diode/led or unknown values. */
function formatValue(comp) {
  if (!comp || comp.type === 'diode' || comp.type === 'led') return null;
  var base = BASE_UNIT[comp.type];
  if (!base) return null;
  var v = baseValue(comp);
  if (v === null) return null;
  if (!(v > 0)) return '0 ' + base;
  var exp = Math.floor(Math.log(v) / Math.log(10) / 3) * 3;
  if (exp < -12) exp = -12;
  if (exp > 9) exp = 9;
  var scaled = v / Math.pow(10, exp);
  var num = scaled >= 100 ? Math.round(scaled)
    : (scaled >= 10 ? Math.round(scaled * 10) / 10
      : Math.round(scaled * 100) / 100);
  return String(num) + ' ' + ENG[exp] + base;
}

function labelFor(comp) {
  var id = (comp && comp.id) || '?';
  var sub = formatValue(comp);
  if (sub === null) {
    if (comp && typeof comp.model === 'string' && comp.model) sub = comp.model;
    else if (comp && comp.value === null && BASE_UNIT[comp.type]) {
      sub = '?';
    } else sub = PRETTY_TYPE[(comp && comp.type)] || '?';
  }
  return { id: id, sub: sub };
}

/* Deterministic layout plan. Never throws on object input. */
function layout(graph) {
  var g = (graph && typeof graph === 'object') ? graph : {};
  var nodes = Array.isArray(g.nodes) ? g.nodes : [];
  var comps = Array.isArray(g.components) ? g.components : [];
  var declared = [];
  var indexOf = {};
  nodes.forEach(function (n) {
    if (n && typeof n.id === 'string' && !(n.id in indexOf)) {
      indexOf[n.id] = declared.length;
      declared.push(n.id);
    }
  });
  var labels = {};
  nodes.forEach(function (n) {
    if (!n || typeof n.id !== 'string' || !(n.id in indexOf)) return;
    var labs = Array.isArray(n.labels) ? n.labels.filter(function (l) {
      return typeof l === 'string' && l;
    }) : [];
    labels[n.id] = labs.length ? labs.join(', ') : n.id;
  });
  var ground = (typeof g.ground_node === 'string' && (g.ground_node in indexOf))
    ? g.ground_node : null;

  var adj = {};
  declared.forEach(function (id) { adj[id] = []; });
  comps.forEach(function (c) {
    var t = terms(c);
    if (typeof t[0] === 'string' && typeof t[1] === 'string' &&
        (t[0] in indexOf) && (t[1] in indexOf) && t[0] !== t[1]) {
      adj[t[0]].push(t[1]);
      adj[t[1]].push(t[0]);
    }
  });
  Object.keys(adj).forEach(function (id) {
    var seen = {};
    adj[id] = adj[id].filter(function (nb) {
      if (seen[nb]) return false;
      seen[nb] = true;
      return true;
    }).sort(function (a, b) { return indexOf[a] - indexOf[b]; });
  });

  var start = null;
  for (var i = 0; i < comps.length; i++) {
    var c = comps[i];
    if (!c || (c.type !== 'voltage_source' && c.type !== 'current_source')) {
      continue;
    }
    var p = terms(c)[0];
    if (typeof p === 'string' && (p in indexOf) && p !== ground) {
      start = p;
      break;
    }
  }
  if (!start) {
    start = declared.filter(function (id) { return id !== ground; })[0]
      || declared[0] || null;
  }
  var order = [];
  var seen = {};
  if (start) {
    var queue = [start];
    seen[start] = true;
    while (queue.length) {
      var id = queue.shift();
      if (id !== ground) order.push(id);
      (adj[id] || []).forEach(function (nb) {
        if (!seen[nb]) { seen[nb] = true; queue.push(nb); }
      });
    }
  }
  declared.forEach(function (id) {
    if (id !== ground && !seen[id]) { seen[id] = true; order.push(id); }
  });

  var tops = [];    // both terminals declared non-ground nodes
  var drops = [];   // one ground terminal, one non-ground node
  var rail = [];    // both terminals ground
  var stubs = [];   // exactly one null terminal, other declared
  var unplaced = []; // anything else (listed, never guessed)
  comps.forEach(function (c) {
    if (!c || typeof c !== 'object') {
      unplaced.push({ comp: c, reason: 'invalid entry' });
      return;
    }
    var t = terms(c);
    var a = t[0];
    var b = t[1];
    var aBad = a !== null && !(typeof a === 'string' && (a in indexOf));
    var bBad = b !== null && !(typeof b === 'string' && (b in indexOf));
    if (aBad || bBad) {
      unplaced.push({ comp: c, reason: 'unknown node' });
      return;
    }
    if (a === null && b === null) {
      unplaced.push({ comp: c, reason: 'no connections' });
      return;
    }
    if (a === null || b === null) {
      stubs.push({ comp: c, node: (a === null) ? b : a });
      return;
    }
    var ag = (a === ground);
    var bg = (b === ground);
    if (ag && bg) { rail.push({ comp: c }); return; }
    if (ag || bg) {
      drops.push({ comp: c, node: ag ? b : a });
      return;
    }
    tops.push({ comp: c, a: a, b: b, level: 0 });
  });

  // Arc stacking: first of a pair on the top line, extras above as arcs.
  var pairCount = {};
  tops.forEach(function (t) {
    var key = (t.a < t.b) ? t.a + '|' + t.b : t.b + '|' + t.a;
    t.level = pairCount[key] || 0;
    pairCount[key] = t.level + 1;
  });
  var maxLevel = 0;
  tops.forEach(function (t) { if (t.level > maxLevel) maxLevel = t.level; });

  // Vertical lanes per node (drops + node stubs share lanes).
  var lanes = {};
  order.forEach(function (id) { lanes[id] = []; });
  drops.forEach(function (d) { lanes[d.node].push({ kind: 'drop', item: d }); });
  var groundStubs = [];
  stubs.forEach(function (s) {
    if (s.node === ground) groundStubs.push(s);
    else lanes[s.node].push({ kind: 'stub', item: s });
  });
  var maxLanes = 1;
  order.forEach(function (id) {
    if (lanes[id].length > maxLanes) maxLanes = lanes[id].length;
  });

  var MLEFT = 110;
  var LANE = 96;
  var gaps = [];
  for (var k = 0; k < order.length; k++) {
    var need = 150;
    var extra = (lanes[order[k]].length - 1) * LANE + 170;
    if (extra > need) need = extra;
    gaps.push(need);
  }
  var X = {};
  var x = MLEFT;
  order.forEach(function (id, pos) {
    X[id] = x;
    x += gaps[pos];
  });
  var YTOP = 100 + maxLevel * 56;
  var SYM_DY = 115;
  var YGND = YTOP + 230;
  var laneX = function (id, lane) { return X[id] + lane * LANE; };

  var maxX = MLEFT + 300;
  order.forEach(function (id) {
    var right = X[id] + (lanes[id].length - 1) * LANE + 150;
    if (right > maxX) maxX = right;
  });
  rail.forEach(function (r, pos) { r.x = MLEFT + pos * 130; });
  rail.forEach(function (r) { if (r.x + 120 > maxX) maxX = r.x + 120; });
  groundStubs.forEach(function (s, pos) {
    s.x = MLEFT + pos * 130;
    if (s.x + 120 > maxX) maxX = s.x + 120;
  });

  var stubBottom = YGND;
  if (groundStubs.length) stubBottom = YGND + 175;
  var bottom = (YGND + 30 > stubBottom) ? YGND + 30 : stubBottom;
  var captionY = bottom + 48;
  return {
    version: g.version,
    order: order, X: X, YTOP: YTOP, YGND: YGND, SYM_DY: SYM_DY,
    labels: labels, ground: ground, laneX: laneX, lanes: lanes,
    tops: tops, drops: drops, rail: rail, stubs: stubs,
    groundStubs: groundStubs, unplaced: unplaced,
    width: Math.ceil(maxX + 40), stubBottom: stubBottom,
    captionY: captionY,
    height: Math.ceil(captionY + 26 + unplaced.length * 18 + 12)
  };
}

/* Symbol painters: local frame, axis along x, terminal 0 at -x. */
function paintSymbol(g, type) {
  var L = 36;
  function wire(x1, x2) {
    g.append(el('line', { x1: x1, y1: 0, x2: x2, y2: 0, 'class': 'sch-wire' }));
  }
  if (type === 'resistor') {
    g.append(el('path', {
      d: 'M ' + (-L) + ' 0 L -24 0 L -19 -9 L -9 9 L 1 -9 L 11 9 ' +
        'L 21 -9 L 24 0 L ' + L + ' 0',
      'class': 'sch-comp'
    }));
  } else if (type === 'capacitor') {
    wire(-L, -4);
    wire(4, L);
    g.append(el('line', { x1: -4, y1: -15, x2: -4, y2: 15, 'class': 'sch-comp' }));
    g.append(el('line', { x1: 4, y1: -15, x2: 4, y2: 15, 'class': 'sch-comp' }));
  } else if (type === 'inductor') {
    wire(-L, -32);
    wire(32, L);
    g.append(el('path', {
      d: 'M -32 0 a 8 8 0 0 1 16 0 a 8 8 0 0 1 16 0 ' +
        'a 8 8 0 0 1 16 0 a 8 8 0 0 1 16 0',
      'class': 'sch-comp'
    }));
  } else if (type === 'diode' || type === 'led') {
    wire(-L, -10);
    wire(10, L);
    g.append(el('polygon', { points: '-10,-13 -10,13 10,0', 'class': 'sch-diode' }));
    g.append(el('line', { x1: 10, y1: -13, x2: 10, y2: 13, 'class': 'sch-comp' }));
    if (type === 'led') {
      g.append(el('path', { d: 'M 12 -16 L 24 -28 M 19 -25 L 24 -28 L 21 -22',
        'class': 'sch-wire sch-thin' }));
      g.append(el('path', { d: 'M 2 -16 L 14 -28 M 11 -25 L 14 -28 L 11 -22',
        'class': 'sch-wire sch-thin' }));
    }
  } else if (type === 'voltage_source' || type === 'current_source') {
    wire(-L, -16);
    wire(16, L);
    g.append(el('circle', { cx: 0, cy: 0, r: 16, 'class': 'sch-comp' }));
    if (type === 'current_source') {
      g.append(el('path', { d: 'M -9 0 L 9 0 M 3 -5 L 9 0 L 3 5',
        'class': 'sch-comp' }));
    }
  } else {
    // Unknown type: box with "?", never a crash.
    wire(-L, -14);
    wire(14, L);
    g.append(el('rect', { x: -14, y: -14, width: 28, height: 28,
      'class': 'sch-comp' }));
    g.append(el('text', { x: 0, y: 5, 'text-anchor': 'middle',
      'class': 'sch-text' }, '?'));
  }
}

function paintGround(g, x, y) {
  [[14, 8], [9, 16], [4, 24]].forEach(function (w) {
    g.append(el('line', { x1: x - w[0], y1: y + w[1], x2: x + w[0],
      y2: y + w[1], 'class': 'sch-wire' }));
  });
}

function originTag(comp) {
  if (!comp) return null;
  if (comp.origin === 'assumed') return 'assumed';
  if (comp.origin === 'user_supplied') return 'user value';
  return null;
}

/* Tags under a component: origin first, then exactly one diff marker. */
function diffTags(comp, changed, differs, differsText, custom) {
  var tags = [];
  var tag = originTag(comp);
  if (tag) tags.push(tag);
  if (changed[comp.id]) tags.push('changed');
  else if (differs[comp.id] && differsText) tags.push(differsText);
  var extra = (custom || {})[comp.id];
  if (Array.isArray(extra)) extra.forEach(function (t) { tags.push(t); });
  return tags;
}

/* One component symbol with wires supplied by the caller. */
function placeSymbol(g, plan, cx, cy, deg, comp, changed) {
  var attrs = { transform: 'translate(' + cx + ' ' + cy + ') rotate(' + deg + ')' };
  if (plan && plan.emph && comp && plan.emph[comp.id]) attrs['class'] = 'sch-emph';
  var sym = el('g', attrs);
  var tag = originTag(comp);
  if (tag) {
    sym.append(el('rect', { x: -42, y: -26, width: 84, height: 52,
      'class': 'sch-assumed' }));
  }
  paintSymbol(sym, comp.type);
  g.append(sym);
  return tag;
}

function drawLabel(g, x, y, anchor, label, tags) {
  g.append(el('text', { x: x, y: y, 'text-anchor': anchor,
    'class': 'sch-text sch-id' }, label.id));
  g.append(el('text', { x: x, y: y + 15, 'text-anchor': anchor,
    'class': 'sch-text' }, label.sub));
  (tags || []).forEach(function (t, i) {
    g.append(el('text', { x: x, y: y + 30 + i * 15, 'text-anchor': anchor,
      'class': 'sch-text sch-tag' }, t));
  });
}

function draw(container, graph, opts) {
  var options = opts || {};
  var changed = {};
  (options.changed || []).forEach(function (id) { changed[id] = true; });
  var differs = {};
  var differsText = '';
  if (options.differs && Array.isArray(options.differs.ids)) {
    options.differs.ids.forEach(function (id) { differs[id] = true; });
    if (typeof options.differs.text === 'string' && options.differs.text) {
      differsText = options.differs.text;
    }
  }
  var custom = (options.tags && typeof options.tags === 'object') ? options.tags : {};
  var emph = {};
  (options.emphasize || []).forEach(function (id) { emph[id] = true; });
  var plan = layout(graph);
  plan.emph = emph;
  container.replaceChildren();
  var W = plan.width;
  var H = plan.height;
  var svg = el('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img',
    'aria-label': 'Schematic drawn from graph v' +
      ((plan.version === undefined || plan.version === null)
        ? '?' : plan.version) });
  svg.append(el('title', null, 'Schematic, automatically drawn from the graph'));
  var X = plan.X;
  var YTOP = plan.YTOP;
  var YGND = plan.YGND;

  // Ground rail.
  if (plan.order.length || plan.rail.length || plan.groundStubs.length ||
      plan.drops.length) {
    svg.append(el('line', { x1: 30, y1: YGND, x2: W - 20, y2: YGND,
      'class': 'sch-wire' }));
  }

  // Node dots + labels.
  plan.order.forEach(function (id) {
    svg.append(el('circle', { cx: X[id], cy: YTOP, r: 4.5, 'class': 'sch-dot' }));
    svg.append(el('text', { x: X[id] - 9, y: YTOP + 22, 'text-anchor': 'end',
      'class': 'sch-text sch-node' }, plan.labels[id]));
  });

  // Top-line components and arcs between non-ground nodes.
  plan.tops.forEach(function (t) {
    var comp = t.comp;
    var tags = diffTags(comp, changed, differs, differsText, custom);
    var label = labelFor(comp);
    var xa = X[t.a];
    var xb = X[t.b];
    var t0 = terms(comp)[0];
    var cx, rot, cy;
    if (t.a === t.b || t.level > 0) {
      // Arc above the line (loops always arc).
      var rise = (t.a === t.b) ? (t.level + 1) * 56 : t.level * 56;
      var ay = YTOP - rise;
      var left = Math.min(xa, xb);
      var right = Math.max(xa, xb);
      if (t.a === t.b) { left = xa - 22; right = xa + 22; }
      cx = (left + right) / 2;
      cy = ay;
      var t0Left = (t0 === t.a) ? (xa <= xb) : (xb < xa);
      if (t.a === t.b) t0Left = true;
      rot = t0Left ? 0 : 180;
      svg.append(el('path', {
        d: 'M ' + xa + ' ' + YTOP + ' L ' + xa + ' ' + ay +
          ' L ' + (cx - 36) + ' ' + ay +
          ' M ' + (cx + 36) + ' ' + ay + ' L ' + xb + ' ' + ay +
          ' L ' + xb + ' ' + YTOP,
        'class': 'sch-wire'
      }));
      placeSymbol(svg, plan, cx, cy, rot, comp, changed);
      drawLabel(svg, cx, cy - 34, 'middle', label, tags);
    } else {
      // Straight run on the top line.
      cx = (xa + xb) / 2;
      cy = YTOP;
      var lo = Math.min(xa, xb);
      var hi = Math.max(xa, xb);
      var t0AtLo = (t0 === t.a) ? (xa <= xb) : (xb < xa);
      rot = t0AtLo ? 0 : 180;
      svg.append(el('line', { x1: lo, y1: YTOP, x2: cx - 36, y2: YTOP,
        'class': 'sch-wire' }));
      svg.append(el('line', { x1: cx + 36, y1: YTOP, x2: hi, y2: YTOP,
        'class': 'sch-wire' }));
      placeSymbol(svg, plan, cx, cy, rot, comp, changed);
      svg.append(el('text', { x: cx, y: cy - 34, 'text-anchor': 'middle',
        'class': 'sch-text sch-id' }, label.id));
      // Value below the wire where there is room.
      svg.append(el('text', { x: cx, y: cy + 32, 'text-anchor': 'middle',
        'class': 'sch-text' }, label.sub));
      tags.forEach(function (tg, i) {
        svg.append(el('text', { x: cx, y: cy + 47 + i * 15,
          'text-anchor': 'middle', 'class': 'sch-text sch-tag' }, tg));
      });
    }
    if (comp.type === 'voltage_source') {
      var plusLeft = (rot === 0);
      var px = plusLeft ? cx - 27 : cx + 27;
      var mx = plusLeft ? cx + 27 : cx - 27;
      svg.append(el('text', { x: px, y: cy - 8, 'text-anchor': 'middle',
        'class': 'sch-text' }, '+'));
      svg.append(el('text', { x: mx, y: cy - 8, 'text-anchor': 'middle',
        'class': 'sch-text' }, '\u2212'));
    }
  });

  // Vertical drops to the ground rail (one lane each).
  plan.order.forEach(function (id) {
    plan.lanes[id].forEach(function (lane, li) {
      var lx = plan.laneX(id, li);
      var comp = lane.item.comp;
      var tags = diffTags(comp, changed, differs, differsText, custom);
      var label = labelFor(comp);
      if (lane.kind === 'drop') {
        var sy = YTOP + plan.SYM_DY;
        var t0 = terms(comp)[0];
        var rot = (t0 === id) ? 90 : -90;
        if (li > 0) {
          svg.append(el('line', { x1: X[id], y1: YTOP, x2: lx, y2: YTOP,
            'class': 'sch-wire' }));
        }
        svg.append(el('line', { x1: lx, y1: YTOP, x2: lx, y2: sy - 36,
          'class': 'sch-wire' }));
        svg.append(el('line', { x1: lx, y1: sy + 36, x2: lx, y2: YGND,
          'class': 'sch-wire' }));
        placeSymbol(svg, plan, lx, sy, rot, comp, changed);
        paintGround(svg, lx, YGND);
        drawLabel(svg, lx + 14, sy - 8, 'start', label, tags);
        if (comp.type === 'voltage_source') {
          var plusTop = (rot === 90);
          svg.append(el('text', { x: lx, y: plusTop ? sy - 24 : sy + 32,
            'text-anchor': 'middle', 'class': 'sch-text' }, '+'));
          svg.append(el('text', { x: lx, y: plusTop ? sy + 32 : sy - 24,
            'text-anchor': 'middle', 'class': 'sch-text' }, '\u2212'));
        }
      } else {
        // Unresolved terminal: vertical stub ending in "?".
        var qy = YTOP + 150;
        if (li > 0) {
          svg.append(el('line', { x1: X[id], y1: YTOP, x2: lx, y2: YTOP,
            'class': 'sch-wire' }));
        }
        var sy2 = YTOP + 80;
        var rot2 = (terms(comp)[0] === id) ? 90 : -90;
        svg.append(el('line', { x1: lx, y1: YTOP, x2: lx, y2: sy2 - 36,
          'class': 'sch-wire' }));
        placeSymbol(svg, plan, lx, sy2, rot2, comp, changed);
        svg.append(el('line', { x1: lx, y1: sy2 + 36, x2: lx, y2: qy,
          'class': 'sch-wire sch-dash' }));
        svg.append(el('text', { x: lx, y: qy + 16, 'text-anchor': 'middle',
          'class': 'sch-text' }, '?'));
        drawLabel(svg, lx + 14, sy2 - 8, 'start', label, tags);
      }
    });
  });

  // Components with both terminals on ground: small run on the rail.
  plan.rail.forEach(function (r) {
    var comp = r.comp;
    var tags = diffTags(comp, changed, differs, differsText, custom);
    placeSymbol(svg, plan, r.x, YGND, 0, comp, changed);
    drawLabel(svg, r.x, YGND - 34, 'middle', labelFor(comp), tags);
  });

  // Unresolved stubs hanging off ground: below the rail, ending in "?".
  plan.groundStubs.forEach(function (s) {
    var comp = s.comp;
    var tags = diffTags(comp, changed, differs, differsText, custom);
    var sy = YGND + 66;
    var rot = (terms(comp)[0] === plan.ground) ? -90 : 90;
    svg.append(el('line', { x1: s.x, y1: YGND, x2: s.x, y2: sy - 36,
      'class': 'sch-wire' }));
    placeSymbol(svg, plan, s.x, sy, rot, comp, changed);
    svg.append(el('line', { x1: s.x, y1: sy + 36, x2: s.x, y2: sy + 66,
      'class': 'sch-wire sch-dash' }));
    svg.append(el('text', { x: s.x, y: sy + 82, 'text-anchor': 'middle',
      'class': 'sch-text' }, '?'));
    drawLabel(svg, s.x + 14, sy - 8, 'start', labelFor(comp), tags);
  });

  if (!plan.order.length && !plan.drops.length && !plan.tops.length &&
      !plan.rail.length && !plan.stubs.length) {
    svg.append(el('text', { x: 40, y: 60, 'class': 'sch-text' },
      'No parts to draw in this version.'));
  }

  // Caption (exact wording) + unplaced list below the drawing.
  var vtext = (plan.version === undefined || plan.version === null)
    ? '?' : plan.version;
  svg.append(el('text', { x: 30, y: plan.captionY, 'class': 'sch-text sch-muted' },
    options.caption ||
    ('Drawn automatically from graph v' + vtext + '. ' +
    'Layout is schematic, not a copy of your drawing.')));
  plan.unplaced.forEach(function (u, i) {
    var cid = (u.comp && u.comp.id) || '?';
    svg.append(el('text', { x: 30, y: plan.captionY + 24 + i * 18,
      'class': 'sch-text sch-muted' },
      'Not drawn: ' + cid + ' (' + u.reason + ').'));
  });

  container.append(svg);
  return plan;
}

var root = (typeof window !== 'undefined') ? window : globalThis;
root.Schematic = { draw: draw, layout: layout, formatValue: formatValue,
  labelFor: labelFor };
})();
