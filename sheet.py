"""Split a scanned design sheet into one square picture per design, on this computer.

The sheets follow the office template: a coloured frame, a header with name, project and date, then a grid of
sketches, each with its handwritten ID above it and any ticks or initials below it. Nothing leaves this computer:
macOS's own tools (PDFKit and sips) turn the upload into pixels, and the rest is plain Python.
"""
import pathlib
import struct
import subprocess
import sys
import tempfile
import zlib

import pdf

ANALYSIS = 1400   # longest side used to find the designs
DETAIL = 7100     # longest side the designs are cut from (or the scan's own size), so fine pencil lines survive
LARGEST = 2000    # each design is saved as a square picture, at most this wide; small ones are never enlarged here
DEBUG = False


class Image:
    """Greyscale picture plus a mask of strongly coloured pixels (the printed frame and logo)."""
    def __init__(self, width, height, grey, coloured):
        self.w, self.h, self.grey, self.coloured = width, height, grey, coloured


class Page:
    """A large BMP kept as bytes; only the parts asked for are turned into grey."""
    def __init__(self, data):
        self.data = data
        self.w, self.h, self.offset, self.step, self.stride, self.top_down, self.order = _layout(data)

    def row(self, y, x0, x1):
        at = self.offset + (y if self.top_down else self.h - 1 - y) * self.stride
        line = self.data[at + x0 * self.step:at + x1 * self.step]
        r, g, b = (line[k::self.step] for k in self.order)
        return bytes((p * 3 + q * 6 + s) // 10 for p, q, s in zip(r, g, b))


def _layout(data):
    """Where the pixels are in the 32-bit or 24-bit BMP that sips writes."""
    offset, = struct.unpack_from("<I", data, 10)
    width, height = struct.unpack_from("<ii", data, 18)
    bits, = struct.unpack_from("<H", data, 28)
    if bits not in (24, 32):
        raise ValueError("Unsupported picture format.")
    compression, = struct.unpack_from("<I", data, 30)
    if bits == 32 and compression == 3:
        masks = struct.unpack_from("<III", data, 54)
        shift = [m.bit_length() - 8 for m in masks]
        order = [s // 8 for s in shift]  # byte index of R, G, B inside each pixel
    else:
        order = [2, 1, 0]
    step = bits // 8
    stride = (width * step + 3) & ~3
    top_down = height < 0
    return width, abs(height), offset, step, stride, top_down, order


def _bmp(data):
    width, height, offset, step, stride, top_down, order = _layout(data)
    grey = bytearray(width * height)
    coloured = bytearray(width * height)
    r_at, g_at, b_at = order
    for y in range(height):
        row = offset + (y if top_down else height - 1 - y) * stride
        line = data[row:row + width * step]
        reds, greens, blues = line[r_at::step], line[g_at::step], line[b_at::step]
        base = y * width
        grey[base:base + width] = bytes((r * 3 + g * 6 + b) // 10 for r, g, b in zip(reds, greens, blues))
        coloured[base:base + width] = bytes(1 if max(r, g, b) - min(r, g, b) > 40 else 0 for r, g, b in zip(reds, greens, blues))
    return Image(width, height, grey, coloured)


def _pictures(data, mime):
    """Return the page as a small Image, used to find the designs, and a detailed Page, used to cut them out."""
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        if mime == "application/pdf":
            if sys.platform != "darwin":
                raise ValueError("Splitting sheets needs macOS. Upload each design separately instead.")
            source = folder / "sheet.pdf"; source.write_bytes(data)
            page = folder / "page.png"
            script = pdf.PDFKIT.replace("'/page-' + (i + 1) + '.png'", "'/page.png'")
            pdf.command(["/usr/bin/osascript", "-l", "JavaScript", "-e", script, str(source), str(folder), "1", str(DETAIL)])
            if not page.exists():
                raise ValueError("The sheet PDF could not be opened.")
        else:
            page = folder / "page"; page.write_bytes(data)
        found = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(page)], capture_output=True, text=True).stdout
        own = max([int(v) for v in found.split() if v.isdigit()], default=0)  # enlarging a scan adds no detail
        images = []
        for size, kind in ((ANALYSIS, _bmp), (max(2 * ANALYSIS, min(DETAIL, own)), Page)):
            out = folder / f"{size}.bmp"
            done = subprocess.run(["sips", "-s", "format", "bmp", "-Z", str(size), str(page), "--out", str(out)], capture_output=True)
            if done.returncode or not out.exists():
                raise ValueError("The sheet could not be read. Upload a PDF, PNG or JPEG scan.")
            images.append(kind(out.read_bytes()))
    return images


def _background(img):
    counts = [0] * 256
    for v in img.grey[::7]: counts[v] += 1
    return max(range(120, 256), key=lambda v: counts[v])


def _frame(img, background):
    """Inside edges of the printed frame (long straight dark lines), or the whole picture when there is none."""
    w, h, g = img.w, img.h, img.grey
    dark = background - 60
    cols = [0] * w; rows = [0] * h
    for y in range(h):
        line = g[y * w:(y + 1) * w]
        hits = [x for x, v in enumerate(line) if v < dark]
        rows[y] = len(hits)
        for x in hits: cols[x] += 1
    tall = [x for x in range(w) if cols[x] > 0.6 * h]
    wide = [y for y in range(h) if rows[y] > 0.6 * w]
    left = max([x for x in tall if x < w / 4], default=None)
    right = min([x for x in tall if x > 3 * w / 4], default=None)
    top = max([y for y in wide if y < h / 4], default=None)
    bottom = min([y for y in wide if y > 3 * h / 4], default=None)
    m = int(0.02 * min(w, h)); pad = max(4, w // 250)
    return (m if left is None else left + pad, m if top is None else top + pad,
            w - m if right is None else right - pad, h - m if bottom is None else bottom - pad)


def _ink(img, box, threshold):
    x0, y0, x1, y1 = box
    w = img.w
    mask = bytearray(w * img.h)
    for y in range(y0, y1):
        a = y * w
        g, c = img.grey[a + x0:a + x1], img.coloured[a + x0:a + x1]
        mask[a + x0:a + x1] = bytes(1 if v < threshold and not k else 0 for v, k in zip(g, c))
    return mask


def _header_bottom(img, box, background):
    """The printed line under the header: the lowest long faint line in the top quarter, else below the logo."""
    x0, y0, x1, y1 = box
    w = img.w; faint = background - 12
    best, most = None, 0.3 * (x1 - x0)
    for y in range(y0, y0 + (y1 - y0) // 4):
        line = img.grey[y * w + x0:y * w + x1]
        n = sum(1 for v in line if v < faint)
        if n > most: best, most = y, n
    if best is None:
        logo = [y for y in range(y0, y0 + (y1 - y0) // 4) if sum(img.coloured[y * w + x0:y * w + x1]) > 3]
        best = logo[-1] if logo else y0
    return best


def _components(mask, w, box):
    """8-connected ink pieces as [x0, y0, x1, y1, pixels], found row by row with runs."""
    x0, y0, x1, y1 = box
    parent = []
    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i
    stats = []
    previous = []
    for y in range(y0, y1):
        row = mask[y * w + x0:y * w + x1]
        runs = []
        x = 0; n = len(row)
        while True:
            x = row.find(1, x)
            if x < 0: break
            e = row.find(0, x)
            if e < 0: e = n
            runs.append([x + x0, e + x0, -1]); x = e
        j = 0
        for run in runs:
            s, e, _ = run
            label = -1
            while j < len(previous) and previous[j][1] < s: j += 1  # previous runs ending before s-1 cannot touch
            k = j
            while k < len(previous) and previous[k][0] <= e:
                other = find(previous[k][2])
                if label < 0: label = other
                elif other != label: parent[other] = label; a, b = stats[label], stats[other]; a[0] = min(a[0], b[0]); a[1] = min(a[1], b[1]); a[2] = max(a[2], b[2]); a[3] = max(a[3], b[3]); a[4] += b[4]
                k += 1
            if label < 0:
                label = len(parent); parent.append(label); stats.append([s, y, e, y + 1, 0])
            label = find(label)
            st = stats[label]; st[0] = min(st[0], s); st[2] = max(st[2], e); st[3] = y + 1; st[4] += e - s
            run[2] = label
        previous = [(s - 1, e, l) for s, e, l in runs]  # widened by one so diagonal neighbours touch
    return [stats[i] for i in range(len(parent)) if find(i) == i]


def png(width, height, pixels, channels=1):
    """Encode 8-bit grey (channels=1) or RGB (channels=3) pixels as PNG."""
    stride = width * channels
    raw = b"".join(b"\0" + bytes(pixels[y * stride:(y + 1) * stride]) for y in range(height))
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
    head = struct.pack(">IIBBBBB", width, height, 8, 0 if channels == 1 else 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


def _cells(comps, box):
    """Group ink pieces into the sheet's grid: rows split at wide empty bands, then cells split at empty columns."""
    x0, y0, x1, y1 = box
    unit = (x1 - x0) / 100  # about 1% of the page width
    real = [c for c in comps if c[4] >= 6 and (c[2] - c[0] >= 3 or c[3] - c[1] >= 3)]  # drop dust
    if not real:
        return []
    # rows
    cover = bytearray(y1 - y0 + 1)
    for c in real:
        cover[c[1] - y0:c[3] - y0] = b"\1" * (c[3] - c[1])
    bands, start, blank = [], None, 0
    for y, v in enumerate(cover):
        if v:
            if start is None: start = y
            blank = 0; end = y + 1
        elif start is not None:
            blank += 1
            if blank >= 3.5 * unit: bands.append((start + y0, end + y0)); start = None
    if start is not None: bands.append((start + y0, end + y0))
    rows = []
    for top, bottom in bands:
        inside = [c for c in real if c[1] >= top and c[3] <= bottom]
        if sum(c[4] for c in inside) and bottom - top >= 2.5 * unit: rows.append((top, bottom, inside))
    if not rows:
        return []
    weight = sorted(sum(c[4] for c in r[2]) for r in rows)[len(rows) // 2]
    rows = [r for r in rows if sum(c[4] for c in r[2]) >= 0.25 * weight]  # stray words such as a note in a margin
    # columns: the sheet's grid columns show up as peaks in how much ink each x position has over the page
    width = x1 - x0
    profile = [0] * (width + 1)
    for c in real:
        for x in range(c[0] - x0, c[2] - x0): profile[x] += c[4] / max(1, c[2] - c[0])
    reach = max(1, int(6 * unit))
    smooth, run = [], sum(profile[:reach])
    for x in range(width + 1):
        smooth.append(run)
        run += (profile[x + reach] if x + reach <= width else 0) - (profile[x - reach] if x - reach >= 0 else 0)
    top = max(smooth) or 1
    peaks = [x for x in range(1, width) if smooth[x] >= 0.35 * top and smooth[x] >= smooth[x - 1] and smooth[x] > smooth[x + 1]]
    centres = []
    for x in peaks:
        if centres and x - centres[-1] < 12 * unit:
            if smooth[x] > smooth[centres[-1]]: centres[-1] = x
        else: centres.append(x)
    if not centres:
        return []
    if DEBUG: print('centres', [round(x + x0) for x in centres], 'unit', round(unit, 1))
    pitch = (centres[-1] - centres[0]) / max(1, len(centres) - 1) if len(centres) > 1 else width
    # usual length of one written ID: lines of writing that sit within a single column
    lines = [max(c[2] for c in ch) - min(c[0] for c in ch) for _, _, inside in rows for ch in _chains(inside, unit)
             if max(c[3] for c in ch) - min(c[1] for c in ch) < 3 * unit and max(c[2] for c in ch) - min(c[0] for c in ch) > 12 * unit
             and max(c[2] for c in ch) - min(c[0] for c in ch) < 0.95 * pitch]
    typical = sorted(lines)[len(lines) // 2] if lines else 0.8 * pitch
    cells = []
    for top_, bottom, inside in rows:
        # join pieces into lines of writing and drawings: side by side with a small gap, or overlapping
        chains = _chains(inside, unit)
        groups = [[] for _ in centres]
        for chain in chains:
            for piece in _split_chain(chain, [x0 + (a + b) / 2 for a, b in zip(centres, centres[1:])], pitch, typical):
                mid = sum((c[0] + c[2]) / 2 * c[4] for c in piece) / max(1, sum(c[4] for c in piece)) - x0
                groups[min(range(len(centres)), key=lambda k: abs(centres[k] - mid))].extend(piece)
        for part in groups:
            for part in _stacked(part, unit):
                cells.append([min(c[0] for c in part), min(c[1] for c in part), max(c[2] for c in part), max(c[3] for c in part), sum(c[4] for c in part), part])
    if cells:
        ink = sorted(c[4] for c in cells)[len(cells) // 2]
        cells = [c for c in cells if c[4] >= 0.2 * ink]
    return cells


def _stacked(parts, unit):
    """Cut a cell that holds several products one above the other (neighbouring columns that are staggered leave no
    empty band across the page). A cut needs a tall blank gap with a real drawing on both sides, so a written ID, ticks,
    initials and the drop hanging under a stud all stay with their own design."""
    if not parts:
        return []
    total = sum(c[4] for c in parts)
    solid = sorted((c for c in parts if c[4] >= max(6, 0.01 * total)), key=lambda c: c[1]) or parts
    blocks = []  # [top, bottom, ink, left, right]
    for c in solid:
        if blocks and c[1] - blocks[-1][1] < 3 * unit:
            blocks[-1][1] = max(blocks[-1][1], c[3]); blocks[-1][2] += c[4]
            blocks[-1][3] = min(blocks[-1][3], c[0]); blocks[-1][4] = max(blocks[-1][4], c[2])
        else: blocks.append([c[1], c[3], c[4], c[0], c[2]])
    most = max(b[2] for b in blocks)
    drawings = [b for b in blocks if b[2] >= 0.2 * most and b[1] - b[0] >= 3 * unit]
    def size(b): return max(b[1] - b[0], b[4] - b[3])
    cuts = [(a[1] + b[0]) / 2 for a, b in zip(drawings, drawings[1:])
            if b[0] - a[1] >= 0.6 * min(size(a), size(b))]
    out = [[] for _ in range(len(cuts) + 1)]
    for c in parts: out[sum((c[1] + c[3]) / 2 > cut for cut in cuts)].append(c)
    return [group for group in out if group]


def _chains(parts, unit):
    """Union pieces that overlap, or sit side by side on one line (gap under 2.2% of the page width, 3.2% when level)."""
    parts = sorted(parts, key=lambda c: c[0])
    parent = list(range(len(parts)))
    def find(i):
        while parent[i] != i: parent[i] = parent[parent[i]]; i = parent[i]
        return i
    for i, a in enumerate(parts):
        for j in range(i + 1, len(parts)):
            b = parts[j]
            if b[0] > a[2] + 3.2 * unit: break
            overlap = min(a[3], b[3]) - max(a[1], b[1])
            touching = b[0] <= a[2] and overlap >= 0
            near = b[0] <= a[2] + 2.2 * unit and overlap >= 0.3 * min(a[3] - a[1], b[3] - b[1])
            level = overlap >= 0.6 * min(a[3] - a[1], b[3] - b[1])  # same line of writing, wider gap allowed
            if touching or near or level: parent[find(j)] = find(i)
    out = {}
    for i, c in enumerate(parts): out.setdefault(find(i), []).append(c)
    return list(out.values())


def _split_chain(chain, boundaries, pitch, typical):
    """A line that runs across a column boundary (two IDs written close together) is cut where the result looks
    most like two separate IDs: a wide gap, a step up or down between the two lines, and two usual-length pieces."""
    pieces = [sorted(chain, key=lambda c: c[0])]
    for edge in boundaries:
        done = []
        for piece in pieces:
            left, right = min(c[0] for c in piece), max(c[2] for c in piece)
            if not (left < edge - 0.15 * pitch and right > edge + 0.15 * pitch) or len(piece) < 2 or right - left < 1.35 * typical:
                done.append(piece); continue
            best = None
            for k in range(1, len(piece)):
                a, b = piece[:k], piece[k:]
                end = max(c[2] for c in a); gap = b[0][0] - end
                where = (end + b[0][0]) / 2
                if abs(where - edge) > 0.3 * pitch: continue
                last = max(a, key=lambda c: c[2]); first = b[0]
                step = abs((last[1] + last[3]) / 2 - (first[1] + first[3]) / 2)
                fit = abs(end - left - typical) + abs(right - b[0][0] - typical)
                score = gap + 2 * step - 0.5 * fit
                if best is None or score > best[0]: best = (score, k)
            if best is None: done.append(piece); continue
            done += [piece[:best[1]], piece[best[1]:]]
        pieces = done
    return pieces


def _tidy(parts, unit):
    """Keep the design and its writing; drop small groups of marks that sit well apart (a note in the margin, dust)."""
    total = sum(c[4] for c in parts)
    keep = [c for c in parts if c[4] >= max(6, 0.01 * total)] or list(parts)
    def gap(a, b): return max(b[0] - a[2], a[0] - b[2], b[1] - a[3], a[1] - b[3], 0)
    groups = []
    for c in sorted(keep, key=lambda c: -c[4]):  # groups of pieces closer than 3% of the page width to each other
        near = [g for g in groups if any(gap(c, o) <= 3 * unit for o in g)]
        merged = [c] + [o for g in near for o in g]
        groups = [g for g in groups if g not in near] + [merged]
    groups.sort(key=lambda g: -sum(c[4] for c in g))
    main = list(groups[0])
    for g in groups[1:]:
        share = sum(c[4] for c in g) / total
        if share >= 0.12 or min(gap(a, b) for a in g for b in main) <= 5 * unit: main += g
    x0, y0, x1, y1 = min(c[0] for c in main), min(c[1] for c in main), max(c[2] for c in main), max(c[3] for c in main)
    dropped = [c for g in groups if g[0] not in main for c in g]
    box = (x0, y0, x1, y1, 0)
    mine = [c for c in parts if c not in dropped and gap(c, box) <= 3 * unit]  # faint dashes and strokes next to it too
    return min(c[0] for c in mine), min(c[1] for c in mine), max(c[2] for c in mine), max(c[3] for c in mine), mine


def split(data, mime):
    """Return (sheet preview PNG, [{"box": [x0, y0, x1, y1] as fractions of the page, "png": bytes}, ...])."""
    small, big = _pictures(data, mime)
    background = _background(small)
    frame = _frame(small, background)
    content = (frame[0], _header_bottom(small, frame, background) + 4, frame[2], frame[3])
    comps = _components(_ink(small, content, background - 16), small.w, content)
    cells = _cells(comps, content)
    unit = (content[2] - content[0]) / 100
    scale = big.w / small.w
    white = background - 6
    designs = []
    with tempfile.TemporaryDirectory() as folder:
        for n, cell in enumerate(cells):
            x0, y0, x1, y1, mine = _tidy(cell[5], unit)
            m = 1.2 * unit
            # stay inside the frame, so its printed lines never show at the edge of a design
            X0, Y0 = int(max(x0 - m, content[0] + 2) * scale), int(max(y0 - m, content[1]) * scale)
            X1, Y1 = int(min(x1 + m, content[2] - 2) * scale), int(min(y1 + m, content[3] - 2) * scale)
            w, h = X1 - X0, Y1 - Y0
            crop = b"".join(big.row(y, X0, X1) for y in range(Y0, Y1))
            crop = bytearray(crop)
            own = set(map(id, mine))
            for other in comps:  # blank ink that belongs to a neighbouring design or a stray note
                if id(other) in own or other[2] * scale < X0 or other[0] * scale > X1 or other[3] * scale < Y0 or other[1] * scale > Y1: continue
                ax0, ay0 = max(X0, int(other[0] * scale) - 1), max(Y0, int(other[1] * scale) - 1)
                ax1, ay1 = min(X1, int(other[2] * scale) + 2), min(Y1, int(other[3] * scale) + 2)
                if any(o[0] * scale < ax1 and o[2] * scale > ax0 and o[1] * scale < ay1 and o[3] * scale > ay0 for o in mine): continue
                for y in range(ay0 - Y0, ay1 - Y0):
                    crop[y * w + ax0 - X0:y * w + ax1 - X0] = b"\xff" * (ax1 - ax0)
            crop = bytes(crop)
            seen, dark = 0, 0  # the darkest half percent becomes black
            for dark in range(256):
                seen += crop.count(dark)
                if seen > len(crop) // 200: break
            black = min(dark, white - 40)
            table = bytes(255 if v >= white else 0 if v <= black else int(255 * ((v - black) / (white - black)) ** 1.6) for v in range(256))
            crop = crop.translate(table)
            side = int(max(w, h) * 1.12)
            left, top = (side - w) // 2, (side - h) // 2
            blank = b"\xff" * side
            rows = [blank] * top + [b"\xff" * left + crop[y * w:(y + 1) * w] + b"\xff" * (side - left - w) for y in range(h)]
            rows += [blank] * (side - top - h)
            path = pathlib.Path(folder, f"{n}.png")
            path.write_bytes(png(side, side, b"".join(rows)))
            if side > LARGEST: subprocess.run(["sips", "-z", str(LARGEST), str(LARGEST), str(path)], capture_output=True)
            designs.append({"box": [round(v, 4) for v in (X0 / big.w, Y0 / big.h, X1 / big.w, Y1 / big.h)], "png": path.read_bytes()})
    preview = png(small.w, small.h, small.grey)
    return preview, designs
