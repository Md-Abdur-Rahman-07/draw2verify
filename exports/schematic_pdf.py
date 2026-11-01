"""Schematic PDF for the selected design (reportlab, A4 landscape).

Draws exports/schematic_layout.py primitives so the PDF matches the
on-screen drawing: same geometry, symbols, polarity, labels and tags.
Page 1 header carries the status lines; below the drawing sit a small
components table and the assumptions. Text streams are uncompressed so
the content stays verifiable. Helvetica only (Latin-1, sanitized).
"""
import io

from reportlab.lib.pagesizes import landscape, A4
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle

from exports import package as package_lib
from exports import schematic_layout as layout_lib

PAGE_W, PAGE_H = landscape(A4)
MARGIN = 36
_FONT_FIX = {'\u2212': '-', '\u03a9': 'Ohm', '\u03bc': '\u00b5',
             '\u03a9': 'Ohm'}


def _text(value):
    text = str(value)
    for src, dst in _FONT_FIX.items():
        text = text.replace(src, dst)
    return text.encode('latin-1', 'replace').decode('latin-1')


def _wrap(pdf, text, font, size, max_width):
    from reportlab.pdfbase import pdfmetrics
    words = str(text).split()
    lines, current = [], ''
    for word in words:
        trial = (current + ' ' + word).strip()
        if pdfmetrics.stringWidth(_text(trial), font, size) <= max_width \
                or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or ['']


class _Painter:
    """Maps layout coordinates (y down) onto the PDF (y up)."""

    def __init__(self, pdf, origin_x, origin_y, scale, plan_height):
        self.pdf = pdf
        self.ox = origin_x
        self.oy = origin_y
        self.s = scale
        self.h = plan_height

    def point(self, x, y):
        return (self.ox + x * self.s, self.oy + (self.h - y) * self.s)

    def width(self, units):
        return max(0.4, units * self.s)

    def line(self, x1, y1, x2, y2, style):
        pdf = self.pdf
        pdf.saveState()
        pdf.setStrokeColorRGB(0, 0, 0)
        pdf.setLineWidth(self.width(1.5 if style == 'thin' else 2))
        if style == 'dash':
            pdf.setDash(5 * self.s, 4 * self.s)
        ax, ay = self.point(x1, y1)
        bx, by = self.point(x2, y2)
        pdf.line(ax, ay, bx, by)
        pdf.restoreState()

    def circle(self, cx, cy, radius):
        pdf = self.pdf
        x, y = self.point(cx, cy)
        pdf.saveState()
        pdf.setFillColorRGB(0, 0, 0)
        pdf.circle(x, y, radius * self.s, stroke=0, fill=1)
        pdf.restoreState()

    def text(self, x, y, anchor, value, style):
        pdf = self.pdf
        px, py = self.point(x, y)
        size = 12 * self.s
        font = 'Helvetica-Bold' if style == 'id' else 'Helvetica'
        pdf.saveState()
        if style == 'muted':
            pdf.setFillColorRGB(0.35, 0.35, 0.35)
        else:
            pdf.setFillColorRGB(0, 0, 0)
        pdf.setFont(font, size)
        clean = _text(value)
        if anchor == 'middle':
            pdf.drawCentredString(px, py, clean)
        elif anchor == 'end':
            pdf.drawRightString(px, py, clean)
        else:
            pdf.drawString(px, py, clean)
        pdf.restoreState()

    def symbol(self, ctype, cx, cy, degrees, frame):
        """Symbol-local frame: x as in SVG, y negated, rotation negated."""
        pdf = self.pdf
        px, py = self.point(cx, cy)
        pdf.saveState()
        pdf.translate(px, py)
        pdf.rotate(-degrees)
        pdf.scale(self.s, self.s)
        pdf.setStrokeColorRGB(0, 0, 0)
        pdf.setFillColorRGB(0, 0, 0)
        if frame:
            pdf.saveState()
            pdf.setLineWidth(1.5)
            pdf.setDash(5, 4)
            pdf.rect(-42, -26, 84, 52, stroke=1, fill=0)
            pdf.restoreState()
        paint = _SYMBOL_PAINT.get(ctype, _paint_unknown)
        paint(pdf)
        pdf.restoreState()


def _wire(pdf, x1, x2, width=2.0):
    pdf.saveState()
    pdf.setLineWidth(width)
    pdf.line(x1, 0, x2, 0)
    pdf.restoreState()


def _polyline(pdf, points, width=2.0):
    path = pdf.beginPath()
    path.moveTo(points[0][0], points[0][1])
    for x, y in points[1:]:
        path.lineTo(x, y)
    pdf.saveState()
    pdf.setLineWidth(width)
    pdf.drawPath(path, stroke=1, fill=0)
    pdf.restoreState()


def _paint_resistor(pdf):
    _polyline(pdf, [(-36, 0), (-24, 0), (-19, 9), (-9, -9), (1, 9),
                     (11, -9), (21, 9), (24, 0), (36, 0)])


def _paint_capacitor(pdf):
    _wire(pdf, -36, -4)
    _wire(pdf, 4, 36)
    pdf.saveState()
    pdf.setLineWidth(2)
    pdf.line(-4, -15, -4, 15)
    pdf.line(4, -15, 4, 15)
    pdf.restoreState()


def _paint_inductor(pdf):
    _wire(pdf, -36, -32)
    _wire(pdf, 32, 36)
    pdf.saveState()
    pdf.setLineWidth(2)
    for center in (-24, -8, 8, 24):
        pdf.arc(center - 8, -8, center + 8, 8, startAng=180, extent=180)
    pdf.restoreState()


def _paint_diode(pdf, led=False):
    _wire(pdf, -36, -10)
    _wire(pdf, 10, 36)
    path = pdf.beginPath()
    path.moveTo(-10, -13)
    path.lineTo(-10, 13)
    path.lineTo(10, 0)
    path.close()
    pdf.drawPath(path, stroke=0, fill=1)
    pdf.saveState()
    pdf.setLineWidth(2)
    pdf.line(10, -13, 10, 13)
    pdf.restoreState()
    if led:
        _polyline(pdf, [(12, 16), (24, 28)], width=1.5)
        _polyline(pdf, [(19, 25), (24, 28), (21, 22)], width=1.5)
        _polyline(pdf, [(2, 16), (14, 28)], width=1.5)
        _polyline(pdf, [(11, 25), (14, 28), (11, 22)], width=1.5)


def _paint_source(pdf, current=False):
    _wire(pdf, -36, -16)
    _wire(pdf, 16, 36)
    pdf.saveState()
    pdf.setLineWidth(2)
    pdf.circle(0, 0, 16, stroke=1, fill=0)
    pdf.restoreState()
    if current:
        _polyline(pdf, [(-9, 0), (9, 0)])
        _polyline(pdf, [(3, 5), (9, 0), (3, -5)])


def _paint_unknown(pdf):
    _wire(pdf, -36, -14)
    _wire(pdf, 14, 36)
    pdf.saveState()
    pdf.setLineWidth(2)
    pdf.rect(-14, -14, 28, 28, stroke=1, fill=0)
    pdf.setFont('Helvetica', 12)
    pdf.drawCentredString(0, -9, '?')
    pdf.restoreState()


_SYMBOL_PAINT = {
    'resistor': _paint_resistor,
    'capacitor': _paint_capacitor,
    'inductor': _paint_inductor,
    'diode': lambda pdf: _paint_diode(pdf, False),
    'led': lambda pdf: _paint_diode(pdf, True),
    'voltage_source': lambda pdf: _paint_source(pdf, False),
    'current_source': lambda pdf: _paint_source(pdf, True),
}


def _components_table_data(graph):
    rows = [['Ref', 'Type', 'Value', 'Nodes']]
    comps = graph.get('components')
    comps = comps if isinstance(comps, list) else []
    for comp in comps:
        if not isinstance(comp, dict):
            continue
        label = layout_lib.label_for(comp)
        nodes = comp.get('nodes')
        nodes = [n for n in nodes] if isinstance(nodes, list) else []
        rows.append([_text(label['id']),
                     _text(layout_lib.PRETTY_TYPE.get(comp.get('type'),
                                                     comp.get('type') or '?')),
                     _text(label['sub']),
                     _text(', '.join(str(n) for n in nodes))])
    return rows


_SOURCE_TYPES = ('voltage_source', 'current_source')
_LABEL_STYLES = ('id', 'sub', 'tag')


def _draw_scale(draw_w, draw_h, plan_w, plan_h):
    """Largest scale that fits the plan; keeps the aspect ratio."""
    return min(draw_w / max(plan_w, 1), draw_h / max(plan_h, 1))


def _move_source_labels(items):
    """Place source id/value labels beside the symbol (no overlap).

    Top-line and rail sources carry their labels above/below the
    symbol, where they can collide with the symbol and its polarity
    marks; drop/stub labels already sit beside the symbol and are
    left alone.
    """
    centers = [(item['c'][0], item['c'][1]) for item in items
               if item.get('k') == 'symbol'
               and item.get('t') in _SOURCE_TYPES
               and isinstance(item.get('c'), list)
               and len(item['c']) == 2]
    if not centers:
        return items
    slots = {-34.0, 32.0, -19.0, -4.0, 47.0}
    tag_slot = {}
    moved = []
    for item in items:
        if item.get('k') != 'text' or item.get('a') != 'middle' \
                or item.get('s') not in _LABEL_STYLES:
            moved.append(item)
            continue
        pos = item.get('p')
        if not isinstance(pos, list) or len(pos) != 2:
            moved.append(item)
            continue
        match = None
        for cx, cy in centers:
            if abs(pos[0] - cx) >= 1e-9:
                continue
            dy = pos[1] - cy
            if any(abs(dy - slot) < 1e-9 for slot in slots):
                match = (cx, cy)
                break
        if match is None:
            moved.append(item)
            continue
        cx, cy = match
        style = item.get('s')
        if style == 'id':
            slot = cy - 8
        elif style == 'sub':
            slot = cy + 7
        else:
            slot = cy + 22 + 15 * tag_slot.get(match, 0)
            tag_slot[match] = tag_slot.get(match, 0) + 1
        fixed = dict(item)
        fixed['p'] = [cx + 44, slot]
        fixed['a'] = 'start'
        moved.append(fixed)
    return moved


def build(bundle):
    """Schematic PDF bytes for an exports.package bundle."""
    graph = bundle['graph']
    plan = layout_lib.layout(graph)
    plan['version'] = bundle['graph_version']
    items = _move_source_labels(layout_lib.drawing_items(plan))
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=landscape(A4), pageCompression=0)
    pdf.setTitle('Draw2Verify schematic')
    avail_w = PAGE_W - 2 * MARGIN

    cursor = PAGE_H - MARGIN
    pdf.setFillColorRGB(0, 0, 0)
    pdf.setFont('Helvetica-Bold', 16)
    pdf.drawString(MARGIN, cursor - 16, 'Draw2Verify schematic')
    cursor -= 16 + 8
    pdf.setFont('Helvetica', 10)
    task = bundle.get('task') or ''
    for line in _wrap(pdf, 'Task: ' + task if task else 'Task: (none)',
                      'Helvetica', 10, avail_w):
        pdf.drawString(MARGIN, cursor - 10, _text(line))
        cursor -= 13
    cursor -= 4
    pdf.setFont('Helvetica', 9)
    for line in package_lib.status_lines(bundle):
        pdf.drawString(MARGIN, cursor - 9, _text(line))
        cursor -= 12
    header_bottom = cursor - 6

    rows = _components_table_data(graph)
    table = Table(rows, repeatRows=1)
    table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('GRID', (0, 0), (-1, -1), 0.5, (0, 0, 0)),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    table_w, table_h = table.wrap(avail_w, PAGE_H)
    assumptions = bundle.get('assumptions') or []
    assume_lines = ['Assumptions:']
    if assumptions:
        for entry in assumptions:
            assume_lines.extend('  ' + part for part in
                                _wrap(pdf, entry, 'Helvetica', 9, avail_w))
    else:
        assume_lines.append('  None recorded.')
    assume_h = len(assume_lines) * 12 + 6
    bottom_y = MARGIN + assume_h + table_h + 12
    draw_h = max(60.0, header_bottom - bottom_y)
    draw_w = avail_w
    scale = _draw_scale(draw_w, draw_h, plan['width'], plan['height'])
    painter = _Painter(pdf, MARGIN, bottom_y, scale, plan['height'])
    for item in items:
        kind = item.get('k')
        if kind == 'line':
            x1, y1, x2, y2 = item['p']
            painter.line(x1, y1, x2, y2, item.get('s') or 'wire')
        elif kind == 'circle':
            (cx, cy), radius = item['c'], item['r']
            painter.circle(cx, cy, radius)
        elif kind == 'symbol':
            (cx, cy) = item['c']
            painter.symbol(item.get('t'), cx, cy, item.get('rot') or 0,
                           bool(item.get('frame')))
        elif kind == 'text':
            (x, y) = item['p']
            painter.text(x, y, item.get('a') or 'start',
                         item.get('t') or '', item.get('s') or 'sub')

    table.drawOn(pdf, MARGIN, bottom_y - table_h - 6)
    pdf.setFont('Helvetica', 9)
    pdf.setFillColorRGB(0, 0, 0)
    ay = bottom_y - table_h - 21
    for line in assume_lines:
        pdf.drawString(MARGIN, ay, _text(line))
        ay -= 12
    pdf.showPage()
    pdf.save()
    return buf.getvalue()
