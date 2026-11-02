/* Draw2Verify simulation plots (Milestone 7, step 2).
 * Inline SVG line charts from real samples only. No libraries.
 * Text via DOM/SVG text nodes (textContent), never raw HTML. */
(function () {
'use strict';
var NS = 'http://www.w3.org/2000/svg';
var PATTERNS = [[], [7, 4], [2, 3], [9, 4, 2, 4]];
var MARKERS = ['circle', 'square', 'triangle', 'cross', 'diamond'];
var W = 640;
var H = 360;
var ML = 66;
var MR = 16;
var MT = 16;
var MB = 52;

function el(name, attrs, text) {
  var e = document.createElementNS(NS, name);
  if (attrs) for (var k in attrs) e.setAttribute(k, attrs[k]);
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
}

function h(name, attrs, text) {
  var e = document.createElement(name);
  if (attrs) for (var k in attrs) {
    if (k === 'className') e.className = attrs[k];
    else e.setAttribute(k, attrs[k]);
  }
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
}

function shortFmt(n) {
  if (typeof n !== 'number' || !isFinite(n)) return '?';
  if (n === 0) return '0';
  var a = Math.abs(n);
  if (a >= 1e6 || a < 1e-3) {
    return n.toExponential(2).replace(/(\.\d*?)0+e/, '$1e').replace(/\.e/, 'e');
  }
  var s = n.toPrecision(4);
  if (s.indexOf('e') >= 0) return s;
  if (s.indexOf('.') >= 0) s = s.replace(/\.?0+$/, '');
  return s;
}

/* Engineering value with unit for table cells ("4 mA", "12 V"). */
function engUnit(v, unit) {
  if (typeof v !== 'number' || !isFinite(v)) return '? ' + (unit || '');
  if (v === 0) return '0 ' + unit;
  var exp = Math.floor(Math.log(Math.abs(v)) / Math.log(10) / 3) * 3;
  var pre = { '-12': 'p', '-9': 'n', '-6': '\u00b5', '-3': 'm', 0: '',
    3: 'k', 6: 'M' }[exp];
  if (pre === undefined) return shortFmt(v) + ' ' + unit;
  var scaled = v / Math.pow(10, exp);
  var num = Math.abs(scaled) >= 100 ? Math.round(scaled)
    : (Math.abs(scaled) >= 10 ? Math.round(scaled * 10) / 10
      : Math.round(scaled * 100) / 100);
  return String(num) + ' ' + pre + unit;
}

function niceTicks(lo, hi, count) {
  if (!(hi > lo)) { lo -= 1; hi += 1; }
  var span = hi - lo;
  var step0 = span / Math.max(1, count);
  var mag = Math.pow(10, Math.floor(Math.log(step0) / Math.log(10)));
  var norm = step0 / mag;
  var step = (norm >= 5) ? 10 * mag : ((norm >= 2) ? 5 * mag
    : ((norm >= 1) ? 2 * mag : mag));
  if (norm < 1) step = mag;
  var ticks = [];
  var v = Math.ceil(lo / step) * step;
  var guard = 0;
  while (v <= hi + step * 1e-9 && guard < 24) {
    ticks.push(Math.round(v / step) * step);
    v += step;
    guard++;
  }
  return { ticks: ticks, step: step };
}

function freqFmt(f) {
  if (f >= 1e6) return shortFmt(f / 1e6) + 'M';
  if (f >= 1e3) return shortFmt(f / 1e3) + 'k';
  return shortFmt(f);
}

function timeScale(maxV) {
  var a = Math.abs(maxV) || 0;
  if (a >= 1) return { f: 1, u: 's' };
  if (a >= 1e-3) return { f: 1e3, u: 'ms' };
  if (a >= 1e-6) return { f: 1e6, u: '\u00b5s' };
  return { f: 1e9, u: 'ns' };
}

function toDB(mag) {
  var m = Math.max(mag, 1e-12);
  return 20 * Math.log(m) / Math.log(10);
}

function hasSamples(sim) {
  if (!sim || typeof sim !== 'object') return false;
  var scale = sim.scale || {};
  var vectors = sim.vectors || {};
  return Array.isArray(scale.values) && scale.values.length > 0 &&
    Object.keys(vectors).length > 0;
}

function probeNames(sim) {
  if (!sim || typeof sim !== 'object') return [];
  return Object.keys(sim.vectors || {}).sort();
}

function seriesFor(sim, probe, wantPhase) {
  var entry = (sim.vectors || {})[probe];
  if (!entry) return null;
  var kind = ((sim.analysis || {}).type);
  if (kind === 'ac' && wantPhase) {
    if (!Array.isArray(entry.phase)) return null;
    return { y: entry.phase, unit: '\u00b0', label: 'Phase' };
  }
  if (kind === 'ac') {
    if (!Array.isArray(entry.magnitude)) return null;
    return { y: entry.magnitude.map(toDB), unit: 'dB', label: 'Magnitude' };
  }
  if (!Array.isArray(entry.values)) return null;
  return { y: entry.values, unit: entry.unit || '', label: '' };
}

function interpY(xs, ys, x) {
  for (var i = 1; i < xs.length; i++) {
    if ((xs[i - 1] <= x && x <= xs[i]) || (xs[i - 1] >= x && x >= xs[i])) {
      var t = (xs[i] === xs[i - 1]) ? 0 : (x - xs[i - 1]) / (xs[i] - xs[i - 1]);
      return ys[i - 1] + t * (ys[i] - ys[i - 1]);
    }
  }
  return null;
}

/* Small op table: node voltages and source currents with units. */
function drawTable(container, sim) {
  var table = h('table', null, null);
  var head = h('tr', null, null);
  head.append(h('th', null, 'Probe'));
  head.append(h('th', null, 'Value'));
  var thead = h('thead', null, null);
  thead.append(head);
  table.append(thead);
  var body = h('tbody', null, null);
  var rows = 0;
  var meas = sim.measurements || {};
  Object.keys(meas).sort().forEach(function (probe) {
    var m = meas[probe] || {};
    if (typeof m.value !== 'number') return;
    var tr = h('tr', null, null);
    tr.append(h('td', null, probe));
    tr.append(h('td', null, engUnit(m.value, m.unit || '')));
    body.append(tr);
    rows++;
  });
  if (!rows) {
    Object.keys(sim.vectors || {}).sort().forEach(function (probe) {
      var entry = sim.vectors[probe] || {};
      var vals = entry.values || [];
      if (!vals.length) return;
      var tr = h('tr', null, null);
      tr.append(h('td', null, probe));
      tr.append(h('td', null, engUnit(vals[0], entry.unit || '')));
      body.append(tr);
    });
  }
  table.append(body);
  var wrap = h('div', { className: 'table-scroll' }, null);
  wrap.append(table);
  container.append(wrap);
  container.append(h('p', { className: 'muted' },
    'Operating point: single values, no sweep to chart.'));
}

/* One operating-point value: measurements first, else first sample. */
function opCell(sim, probe) {
  var m = ((sim.measurements || {})[probe]) || {};
  if (typeof m.value === 'number') return { value: m.value, unit: m.unit || '' };
  var entry = (sim.vectors || {})[probe] || {};
  var vals = entry.values || [];
  if (vals.length && typeof vals[0] === 'number') {
    return { value: vals[0], unit: entry.unit || '' };
  }
  return null;
}

function fmtDelta(d, unit) {
  if (typeof d !== 'number' || !isFinite(d)) return '?';
  if (d === 0) return '0 ' + (unit || '');
  return (d > 0 ? '+' : '') + engUnit(d, unit || '');
}

/* DC operating-point comparison: value table plus paired bars.
 * A single point has no sweep to chart, so op pairs never draw lines. */
function drawOpCompare(container, simA, simB, opts) {
  var labelA = opts.labelA || 'Original';
  var labelB = opts.labelB || 'Alternative';
  var keys = {};
  [simA, simB].forEach(function (sim) {
    Object.keys(sim.measurements || {}).forEach(function (p) { keys[p] = true; });
    Object.keys(sim.vectors || {}).forEach(function (p) { keys[p] = true; });
  });
  var probes = Object.keys(keys).sort().filter(function (p) {
    return opCell(simA, p) || opCell(simB, p);
  });
  var table = h('table', null, null);
  var thead = h('thead', null, null);
  var head = h('tr', null, null);
  head.append(h('th', null, 'Probe'));
  head.append(h('th', null, labelA));
  head.append(h('th', null, labelB));
  head.append(h('th', null, 'Change'));
  thead.append(head);
  table.append(thead);
  var body = h('tbody', null, null);
  var rows = [];
  probes.forEach(function (probe) {
    var a = opCell(simA, probe);
    var b = opCell(simB, probe);
    var unit = (a && a.unit) || (b && b.unit) || '';
    var tr = h('tr', null, null);
    tr.append(h('td', null, probe));
    tr.append(h('td', null, a ? engUnit(a.value, a.unit) : '—'));
    tr.append(h('td', null, b ? engUnit(b.value, b.unit) : '—'));
    tr.append(h('td', null, (a && b) ? fmtDelta(b.value - a.value, unit) : '—'));
    body.append(tr);
    rows.push({ probe: probe, a: a, b: b });
  });
  table.append(body);
  var wrap = h('div', { className: 'table-scroll' }, null);
  wrap.append(table);
  container.append(wrap);
  if (!rows.length) {
    container.append(h('p', { className: 'muted' },
      'No operating-point values to compare.'));
    return;
  }
  var vals = [];
  rows.forEach(function (r) {
    if (r.a) vals.push(r.a.value);
    if (r.b) vals.push(r.b.value);
  });
  var lo = Math.min.apply(null, [0].concat(vals));
  var hi = Math.max.apply(null, [0].concat(vals));
  if (!(hi > lo)) hi = lo + 1;
  var BW = 640;
  var ML = 150;
  var MR = 110;
  var BH = rows.length * 46 + 24;
  var x = function (v) { return ML + (v - lo) / (hi - lo) * (BW - ML - MR); };
  var svg = el('svg', { viewBox: '0 0 ' + BW + ' ' + BH, role: 'img',
    'class': 'plot-bars', 'aria-label': 'Operating-point comparison bars' });
  svg.append(el('title', null, 'Operating-point comparison bars'));
  var x0 = x(0);
  svg.append(el('line', { x1: x0, y1: 8, x2: x0, y2: BH - 8, 'class': 'axis' }));
  rows.forEach(function (r, i) {
    var y0 = 12 + i * 46;
    svg.append(el('text', { x: ML - 8, y: y0 + 24, 'text-anchor': 'end',
      'class': 'sch-text sch-tick' }, r.probe));
    [{ cell: r.a, cls: 'opbar-a', y: y0 },
     { cell: r.b, cls: 'opbar-b', y: y0 + 15 }].forEach(function (bar) {
      if (!bar.cell) return;
      var v = bar.cell.value;
      var left = Math.min(x0, x(v));
      var right = Math.max(x0, x(v));
      svg.append(el('rect', { x: left.toFixed(1), y: bar.y,
        width: Math.max(right - left, 1).toFixed(1), height: 12,
        'class': bar.cls }));
      if (v >= 0) {
        svg.append(el('text', { x: right + 5, y: bar.y + 10,
          'class': 'sch-text sch-tick' }, engUnit(v, bar.cell.unit)));
      } else {
        svg.append(el('text', { x: left - 5, y: bar.y + 10,
          'text-anchor': 'end',
          'class': 'sch-text sch-tick' }, engUnit(v, bar.cell.unit)));
      }
    });
  });
  container.append(svg);
  var legend = h('div', { className: 'legend' }, null);
  [{ cls: 'opbar-a', name: labelA }, { cls: 'opbar-b', name: labelB }].forEach(
    function (item) {
      var wrap2 = h('span', { className: 'legend-item' }, null);
      var sw = el('svg', { width: 34, height: 12, 'aria-hidden': 'true' });
      sw.append(el('rect', { x: 2, y: 1, width: 30, height: 10,
        'class': item.cls }));
      wrap2.append(sw);
      wrap2.append(h('span', null, item.name));
      legend.append(wrap2);
    });
  container.append(legend);
}

function drawChart(container, simA, simB, opts) {
  var state = { probes: {}, phase: false };
  probeNames(simA).forEach(function (p) { state.probes[p] = true; });
  if (simB) {
    Object.keys(state.probes).forEach(function (p) {
      if (!((simB.vectors || {})[p])) delete state.probes[p];
    });
  }
  var kind = ((simA.analysis || {}).type);
  var isAC = (kind === 'ac');

  var controls = h('div', { className: 'plot-controls' }, null);
  var body = h('div', null, null);
  container.append(controls);
  container.append(body);

  function activeProbes() {
    return Object.keys(state.probes).filter(function (p) { return state.probes[p]; });
  }

  function rebuild() {
    controls.replaceChildren();
    Object.keys(state.probes).sort().forEach(function (probe) {
      var lab = h('label', { className: 'plot-check' }, null);
      var box = h('input', { type: 'checkbox' }, null);
      box.checked = !!state.probes[probe];
      box.setAttribute('aria-label', 'Show ' + probe);
      box.addEventListener('change', function () {
        state.probes[probe] = box.checked;
        rebuild();
      });
      lab.append(box);
      lab.append(h('span', null, probe));
      controls.append(lab);
    });
    if (isAC) {
      var plab = h('label', { className: 'plot-check' }, null);
      var pbox = h('input', { type: 'checkbox' }, null);
      pbox.checked = state.phase;
      pbox.setAttribute('aria-label', 'Show phase instead of magnitude');
      pbox.addEventListener('change', function () {
        state.phase = pbox.checked;
        rebuild();
      });
      plab.append(pbox);
      plab.append(h('span', null, 'Show phase'));
      controls.append(plab);
    }
    render();
  }

  function xMeta() {
    var scale = simA.scale || {};
    if (isAC) return { log: true, name: 'Frequency', unit: 'Hz' };
    if (kind === 'tran') {
      var ts = timeScale(Math.max.apply(null, scale.values.concat([0]).map(Math.abs)));
      return { log: false, name: 'Time', unit: ts.u, factor: ts.f };
    }
    if (kind === 'dc') {
      return { log: false, name: String(scale.name || 'Sweep'),
        unit: String(scale.unit || '') };
    }
    return { log: false, name: 'Point', unit: '' };
  }

  function render() {
    body.replaceChildren();
    var probes = activeProbes();
    if (!probes.length) {
      body.append(h('p', { className: 'muted' },
        'Tick a probe above to draw it.'));
      return;
    }
    var xm = xMeta();
    var xs = (simA.scale.values || []).slice();
    if (xm.factor) xs = xs.map(function (v) { return v * xm.factor; });
    var lines = [];
    probes.forEach(function (probe, i) {
      var sa = seriesFor(simA, probe, state.phase);
      if (sa) {
        lines.push({ probe: probe, side: 'A', series: sa,
          dash: simB ? [] : PATTERNS[i % PATTERNS.length],
          marker: MARKERS[i % MARKERS.length] });
      }
      if (simB) {
        var sb = seriesFor(simB, probe, state.phase);
        if (sb) {
          lines.push({ probe: probe, side: 'B', series: sb,
            dash: [7, 4], marker: MARKERS[i % MARKERS.length] });
        }
      }
    });
    if (!lines.length) {
      body.append(h('p', { className: 'muted' },
        'No simulation data for this version.'));
      return;
    }
    var yUnit = lines[0].series.unit;
    var mixed = lines.some(function (l) { return l.series.unit !== yUnit; });
    var allY = [];
    lines.forEach(function (l) {
      l.series.y.forEach(function (v) { allY.push(v); });
    });
    var yLo = Math.min.apply(null, allY);
    var yHi = Math.max.apply(null, allY);
    if (!(yHi > yLo)) { yHi = yLo + 1; yLo -= 1; }
    var pad = (yHi - yLo) * 0.08;
    yLo -= pad;
    yHi += pad;

    var xLo, xHi, logX = !!xm.log;
    if (logX) {
      var pos = xs.filter(function (v) { return v > 0; });
      if (!pos.length) {
        body.append(h('p', { className: 'muted' },
          'No simulation data for this version.'));
        return;
      }
      xLo = Math.log(Math.min.apply(null, pos)) / Math.log(10);
      xHi = Math.log(Math.max.apply(null, pos)) / Math.log(10);
      if (!(xHi > xLo)) xHi = xLo + 1;
    } else {
      xLo = Math.min.apply(null, xs);
      xHi = Math.max.apply(null, xs);
      if (!(xHi > xLo)) { xHi = xLo + 1; xLo -= 1; }
    }
    var px = function (x) {
      var t = logX
        ? (Math.log(x) / Math.log(10) - xLo) / (xHi - xLo)
        : (x - xLo) / (xHi - xLo);
      return ML + t * (W - ML - MR);
    };
    var py = function (y) {
      return MT + (1 - (y - yLo) / (yHi - yLo)) * (H - MT - MB);
    };

    var svg = el('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img',
      'class': 'plot-chart', 'aria-label': 'Simulation chart' });
    svg.append(el('title', null, 'Simulation chart'));

    // Gridlines + axes.
    var yt = niceTicks(yLo, yHi, 5);
    yt.ticks.forEach(function (v) {
      var y = py(v);
      svg.append(el('line', { x1: ML, y1: y, x2: W - MR, y2: y,
        'class': 'grid' }));
      svg.append(el('text', { x: ML - 8, y: y + 4, 'text-anchor': 'end',
        'class': 'sch-text sch-tick' }, shortFmt(v)));
    });
    if (logX) {
      var d0 = Math.ceil(xLo);
      var d1 = Math.floor(xHi);
      for (var d = d0; d <= d1; d++) {
        var gx = px(Math.pow(10, d));
        svg.append(el('line', { x1: gx, y1: MT, x2: gx, y2: H - MB,
          'class': 'grid' }));
        svg.append(el('text', { x: gx, y: H - MB + 20, 'text-anchor': 'middle',
          'class': 'sch-text sch-tick' }, freqFmt(Math.pow(10, d))));
      }
    } else {
      var xt = niceTicks(xLo, xHi, 6);
      xt.ticks.forEach(function (v) {
        var gx2 = px(v);
        svg.append(el('line', { x1: gx2, y1: MT, x2: gx2, y2: H - MB,
          'class': 'grid' }));
        svg.append(el('text', { x: gx2, y: H - MB + 20, 'text-anchor': 'middle',
          'class': 'sch-text sch-tick' }, shortFmt(v)));
      });
    }
    svg.append(el('line', { x1: ML, y1: MT, x2: ML, y2: H - MB, 'class': 'axis' }));
    svg.append(el('line', { x1: ML, y1: H - MB, x2: W - MR, y2: H - MB,
      'class': 'axis' }));
    var yLabel = isAC ? (state.phase ? 'Phase (\u00b0)' : 'Magnitude (dB)')
      : (xm.name === 'Time' ? 'Value' + (mixed ? '' : ' (' + yUnit + ')')
        : (mixed ? 'Value' : 'Value (' + yUnit + ')'));
    svg.append(el('text', { x: 14, y: (H - MB + MT) / 2, 'text-anchor': 'middle',
      'class': 'sch-text sch-tick',
      transform: 'rotate(-90 14 ' + ((H - MB + MT) / 2) + ')' }, yLabel));
    svg.append(el('text', { x: (ML + W - MR) / 2, y: H - 8,
      'text-anchor': 'middle', 'class': 'sch-text sch-tick' },
      xm.unit ? xm.name + ' (' + xm.unit + ')' : xm.name));

    // Data lines + markers.
    lines.forEach(function (line) {
      var ys = line.series.y;
      var n = Math.min(xs.length, ys.length);
      var d = '';
      for (var i = 0; i < n; i++) {
        if (!(xs[i] > 0) && logX) continue;
        d += (d ? ' L ' : 'M ') + px(xs[i]).toFixed(1) + ' ' + py(ys[i]).toFixed(1);
      }
      var attrs = { d: d, 'class': 'plot-line' };
      if (line.dash.length) attrs['stroke-dasharray'] = line.dash.join(' ');
      svg.append(el('path', attrs));
      var every = Math.max(1, Math.ceil(n / 12));
      for (var m = 0; m < n; m += every) {
        if (!(xs[m] > 0) && logX) continue;
        paintMarker(svg, line.marker, px(xs[m]), py(ys[m]));
      }
    });

    // -3 dB markers (magnitude view only).
    if (isAC && !state.phase) {
      probes.forEach(function (probe) {
        var f3 = (((simA.measurements || {})[probe] || {}).f3db_hz);
        if (typeof f3 !== 'number' || !(f3 > 0)) return;
        var entry = (simA.vectors[probe] || {});
        if (!Array.isArray(entry.magnitude)) return;
        var yv = interpY(simA.scale.values, entry.magnitude.map(toDB), f3);
        if (yv === null) return;
        var mx = px(f3);
        var my = py(yv);
        if (mx < ML || mx > W - MR || my < MT || my > H - MB) return;
        svg.append(el('line', { x1: mx, y1: MT, x2: mx, y2: H - MB,
          'class': 'plot-f3' }));
        svg.append(el('circle', { cx: mx, cy: my, r: 4, 'class': 'plot-f3dot' }));
        svg.append(el('text', { x: mx + 6, y: my - 8,
          'class': 'sch-text sch-tick' }, '\u22123 dB: ' + freqFmt(f3) + ' Hz'));
      });
    }

    body.append(svg);

    // Legend.
    var legend = h('div', { className: 'legend' }, null);
    lines.forEach(function (line) {
      var item = h('span', { className: 'legend-item' }, null);
      var sw = el('svg', { width: 34, height: 12, 'aria-hidden': 'true' });
      var sattrs = { x1: 2, y1: 6, x2: 32, y2: 6, 'class': 'plot-line' };
      if (line.dash.length) sattrs['stroke-dasharray'] = line.dash.join(' ');
      sw.append(el('line', sattrs));
      paintMarker(sw, line.marker, 17, 6);
      item.append(sw);
      var name = line.probe + (line.series.unit ? ' (' + line.series.unit + ')' : '');
      if (simB) {
        name = (line.side === 'A' ? opts.labelA : opts.labelB) + ' \u00b7 ' + name;
      }
      item.append(h('span', null, name));
      legend.append(item);
    });
    body.append(legend);
  }

  rebuild();
}

function paintMarker(svg, kind, x, y) {
  if (kind === 'circle') {
    svg.append(el('circle', { cx: x, cy: y, r: 3.5, 'class': 'plot-marker' }));
  } else if (kind === 'square') {
    svg.append(el('rect', { x: x - 3, y: y - 3, width: 6, height: 6,
      'class': 'plot-marker' }));
  } else if (kind === 'triangle') {
    svg.append(el('polygon', { points: x + ',' + (y - 4) + ' ' + (x - 4) + ',' +
      (y + 3) + ' ' + (x + 4) + ',' + (y + 3), 'class': 'plot-marker' }));
  } else if (kind === 'diamond') {
    svg.append(el('polygon', { points: x + ',' + (y - 4) + ' ' + (x + 4) + ',' +
      y + ' ' + x + ',' + (y + 4) + ' ' + (x - 4) + ',' + y,
      'class': 'plot-marker' }));
  } else {
    svg.append(el('path', { d: 'M ' + (x - 3.5) + ' ' + (y - 3.5) +
      ' L ' + (x + 3.5) + ' ' + (y + 3.5) + ' M ' + (x + 3.5) + ' ' +
      (y - 3.5) + ' L ' + (x - 3.5) + ' ' + (y + 3.5), 'class': 'plot-marker' }));
  }
}

function draw(container, sim, opts) {
  var options = opts || {};
  options.labelA = options.labelA || 'Original';
  options.labelB = options.labelB || 'Alternative';
  container.replaceChildren();
  var overlay = options.overlay || null;
  if (!hasSamples(sim)) {
    container.append(h('p', { className: 'muted' },
      'No simulation data for this version.'));
    return;
  }
  var kind = ((sim.analysis || {}).type);
  if (overlay && (!hasSamples(overlay) ||
      ((overlay.analysis || {}).type) !== kind)) {
    overlay = null;
  }
  if (kind === 'op') {
    if (overlay) drawOpCompare(container, sim, overlay, options);
    else drawTable(container, sim);
    return;
  }
  if (kind !== 'ac' && kind !== 'dc' && kind !== 'tran') {
    container.append(h('p', { className: 'muted' },
      'No simulation data for this version.'));
    return;
  }
  drawChart(container, sim, overlay, options);
}

var root = (typeof window !== 'undefined') ? window : globalThis;
root.Plots = { draw: draw, hasSamples: hasSamples, probeNames: probeNames };
})();
