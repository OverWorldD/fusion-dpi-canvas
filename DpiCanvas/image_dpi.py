"""Read pixel size and DPI from PNG, JPEG, TIFF and BMP using only stdlib.

No Pillow/PIL: Fusion's bundled Python does not guarantee it.
Returns dict: format, width_px, height_px, dpi_x, dpi_y (or None), source.
Physical size: mm = px / dpi * 25.4
"""
import struct

MM_PER_INCH = 25.4


def _result(fmt, w, h, dx=None, dy=None, source=None):
    if dx and not dy:
        dy = dx
    if dy and not dx:
        dx = dy
    return {"format": fmt, "width_px": int(w), "height_px": int(h),
            "dpi_x": float(dx) if dx else None,
            "dpi_y": float(dy) if dy else None, "source": source}


def physical_mm(info):
    """(width_mm, height_mm) or None if DPI unknown."""
    if not info.get("dpi_x") or not info.get("dpi_y"):
        return None
    return (info["width_px"] / info["dpi_x"] * MM_PER_INCH,
            info["height_px"] / info["dpi_y"] * MM_PER_INCH)


# ---------------------------------------------------------------- PNG
def _png(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    w = h = None
    dx = dy = None
    pos = 8
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        if ctype == b"IHDR" and len(chunk) >= 8:
            w, h = struct.unpack(">II", chunk[:8])
        elif ctype == b"pHYs" and len(chunk) >= 9:
            ppux, ppuy, unit = struct.unpack(">IIB", chunk[:9])
            if unit == 1 and ppux and ppuy:  # pixels per metre
                dx, dy = ppux * 0.0254, ppuy * 0.0254
        elif ctype == b"IEND":
            break
        pos += 12 + length
    if w is None:
        raise ValueError("PNG utan IHDR")
    return _result("PNG", w, h, dx, dy, "pHYs" if dx else None)


# ---------------------------------------------------------------- TIFF / EXIF
_TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4,
               10: 8, 11: 4, 12: 8, 13: 4}


def _tiff_tags(data, base=0):
    """Parse first IFD of a TIFF block starting at base. Returns tag dict."""
    if len(data) < base + 8:
        return {}
    bo = data[base:base + 2]
    if bo == b"II":
        e = "<"
    elif bo == b"MM":
        e = ">"
    else:
        return {}
    magic = struct.unpack(e + "H", data[base + 2:base + 4])[0]
    if magic != 42:
        return {}
    ifd_off = struct.unpack(e + "I", data[base + 4:base + 8])[0]
    pos = base + ifd_off
    if pos + 2 > len(data):
        return {}
    count = struct.unpack(e + "H", data[pos:pos + 2])[0]
    tags = {}
    for i in range(count):
        entry = pos + 2 + i * 12
        if entry + 12 > len(data):
            break
        tag, typ, num = struct.unpack(e + "HHI", data[entry:entry + 8])
        raw4 = data[entry + 8:entry + 12]
        size = _TYPE_SIZES.get(typ, 1) * num
        if size <= 4:
            raw = raw4[:size]
        else:
            off = struct.unpack(e + "I", raw4)[0]
            raw = data[base + off:base + off + size]
        tags[tag] = _tiff_value(e, typ, num, raw)
    return tags


def _tiff_value(e, typ, num, raw):
    try:
        if typ == 3:
            vals = struct.unpack(e + "H" * num, raw[:2 * num])
        elif typ == 4:
            vals = struct.unpack(e + "I" * num, raw[:4 * num])
        elif typ == 5:  # RATIONAL
            vals = []
            for i in range(num):
                n, d = struct.unpack(e + "II", raw[i * 8:i * 8 + 8])
                vals.append(n / d if d else 0)
            vals = tuple(vals)
        elif typ == 10:  # SRATIONAL
            vals = []
            for i in range(num):
                n, d = struct.unpack(e + "ii", raw[i * 8:i * 8 + 8])
                vals.append(n / d if d else 0)
            vals = tuple(vals)
        elif typ in (1, 6, 7):
            vals = tuple(raw[:num])
        elif typ == 8:
            vals = struct.unpack(e + "h" * num, raw[:2 * num])
        elif typ == 9:
            vals = struct.unpack(e + "i" * num, raw[:4 * num])
        else:
            return None
    except Exception:
        return None
    return vals[0] if len(vals) == 1 else vals


def _dpi_from_tags(tags):
    """Tags 282/283 resolution, 296 unit: 2=inch, 3=cm, 1=none."""
    unit = tags.get(296, 2)
    rx, ry = tags.get(282), tags.get(283)
    if not rx:
        return None, None
    factor = 1.0 if unit == 2 else 2.54 if unit == 3 else None
    if factor is None:
        return None, None
    return rx * factor, (ry * factor if ry else rx * factor)


def _tiff(data):
    if data[:2] not in (b"II", b"MM"):
        return None
    tags = _tiff_tags(data, 0)
    w, h = tags.get(256), tags.get(257)
    if not w or not h:
        raise ValueError("TIFF utan ImageWidth/ImageLength")
    dx, dy = _dpi_from_tags(tags)
    return _result("TIFF", w, h, dx, dy, "TIFF 282/283/296" if dx else None)


# ---------------------------------------------------------------- JPEG
_SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
        0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def _jpeg(data):
    if data[:2] != b"\xff\xd8":
        return None
    w = h = None
    dx = dy = None
    source = None
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            pos += 1
            continue
        marker = data[pos + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        if marker == 0xDA:  # start of scan, metadata ended
            break
        length = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        seg = data[pos + 4:pos + 2 + length]
        if marker == 0xE0 and seg[:5] == b"JFIF\x00" and len(seg) >= 12:
            units = seg[7]
            xd, yd = struct.unpack(">HH", seg[8:12])
            if xd and yd and units == 1:
                dx, dy, source = float(xd), float(yd), "JFIF"
            elif xd and yd and units == 2:  # dots per cm
                dx, dy, source = xd * 2.54, yd * 2.54, "JFIF dpcm"
        elif marker == 0xE1 and seg[:6] == b"Exif\x00\x00":
            tags = _tiff_tags(seg, 6)
            ex, ey = _dpi_from_tags(tags)
            if ex:  # EXIF wins over JFIF placeholder values like 72/96
                dx, dy, source = ex, ey, "EXIF 282/283/296"
        elif marker in _SOF and len(seg) >= 5:
            h, w = struct.unpack(">HH", seg[1:5])
        pos += 2 + length
    if w is None:
        raise ValueError("JPEG utan SOF (bildstorlek)")
    return _result("JPEG", w, h, dx, dy, source)


# ---------------------------------------------------------------- BMP
def _bmp(data):
    if data[:2] != b"BM" or len(data) < 54:
        return None
    header_size = struct.unpack("<I", data[14:18])[0]
    if header_size < 40:
        return None
    w, h = struct.unpack("<ii", data[18:26])
    ppmx, ppmy = struct.unpack("<ii", data[38:46])
    dx = ppmx * 0.0254 if ppmx > 0 else None
    dy = ppmy * 0.0254 if ppmy > 0 else None
    return _result("BMP", abs(w), abs(h), dx, dy, "BMP ppm" if dx else None)


def read_image_info(path):
    with open(path, "rb") as f:
        data = f.read()
    for parser in (_png, _jpeg, _tiff, _bmp):
        info = parser(data)
        if info:
            return info
    raise ValueError("Unknown image format. Supported: PNG, JPEG, TIFF, BMP. "
                     "Fusion canvas supports PNG/JPG/TIF.")
