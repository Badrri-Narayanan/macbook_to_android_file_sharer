"""QR code encoder: byte mode, error-correction level L, versions 1-5, mask 0."""

_QR_DATA_CODEWORDS = {1: 19, 2: 34, 3: 55, 4: 80, 5: 108}
_QR_EC_CODEWORDS = {1: 7, 2: 10, 3: 15, 4: 20, 5: 26}
_QR_FORMAT_L_MASK0 = 0b111011111000100


def _rs_remainder(data, n):
    exp, log, x = [0] * 512, [0] * 256, 1
    for i in range(255):
        exp[i], log[x] = x, i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    gen = [1]
    for i in range(n):
        nxt = [0] * (len(gen) + 1)
        for j, g in enumerate(gen):
            nxt[j] ^= g
            if g:
                nxt[j + 1] ^= exp[log[g] + i]
        gen = nxt
    rem = [0] * n
    for byte in data:
        factor = byte ^ rem[0]
        rem = rem[1:] + [0]
        if factor:
            for j in range(n):
                if gen[j + 1]:
                    rem[j] ^= exp[log[gen[j + 1]] + log[factor]]
    return rem


def qr_matrix(text):
    """Return the QR code for `text` as a square list of rows of booleans (True = dark)."""
    payload = text.encode("utf-8")
    version = next((v for v in sorted(_QR_DATA_CODEWORDS)
                    if len(payload) + 2 <= _QR_DATA_CODEWORDS[v]), None)
    if version is None:
        raise ValueError("text too long for the built-in QR encoder")
    capacity = _QR_DATA_CODEWORDS[version]

    bits = [0, 1, 0, 0] + [(len(payload) >> i) & 1 for i in range(7, -1, -1)]
    for byte in payload:
        bits += [(byte >> i) & 1 for i in range(7, -1, -1)]
    bits += [0] * min(4, capacity * 8 - len(bits))
    bits += [0] * (-len(bits) % 8)
    data = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    for pad in range(capacity - len(data)):
        data.append(0xEC if pad % 2 == 0 else 0x11)
    codewords = data + _rs_remainder(data, _QR_EC_CODEWORDS[version])

    size = 17 + 4 * version
    dark = [[False] * size for _ in range(size)]
    fixed = [[False] * size for _ in range(size)]

    def put(row, col, value):
        if 0 <= row < size and 0 <= col < size:
            dark[row][col] = bool(value)
            fixed[row][col] = True

    for i in range(size):
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)
    for crow, ccol in ((3, 3), (3, size - 4), (size - 4, 3)):
        for dr in range(-4, 5):
            for dc in range(-4, 5):
                put(crow + dr, ccol + dc, max(abs(dr), abs(dc)) not in (2, 4))
    if version >= 2:
        centre = 4 * version + 10
        for dr in range(-2, 3):
            for dc in range(-2, 3):
                put(centre + dr, centre + dc, max(abs(dr), abs(dc)) != 1)

    def fmt(i):
        return (_QR_FORMAT_L_MASK0 >> i) & 1

    for i in range(6):
        put(i, 8, fmt(i))
    put(7, 8, fmt(6))
    put(8, 8, fmt(7))
    put(8, 7, fmt(8))
    for i in range(9, 15):
        put(8, 14 - i, fmt(i))
    for i in range(8):
        put(8, size - 1 - i, fmt(i))
    for i in range(8, 15):
        put(size - 15 + i, 8, fmt(i))
    put(size - 8, 8, True)

    index, right = 0, size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                col = right - j
                upward = ((right + 1) & 2) == 0
                row = size - 1 - vert if upward else vert
                if fixed[row][col]:
                    continue
                bit = 0
                if index < len(codewords) * 8:
                    bit = (codewords[index >> 3] >> (7 - (index & 7))) & 1
                    index += 1
                dark[row][col] = bool(bit) != ((row + col) % 2 == 0)
        right -= 2
    return dark


def qr_svg(text, quiet=4):
    """Render the QR code as an SVG image, black on white."""
    matrix = qr_matrix(text)
    size = len(matrix) + 2 * quiet
    path = "".join("M%d %dh1v1h-1z" % (c + quiet, r + quiet)
                   for r, row in enumerate(matrix) for c, value in enumerate(row) if value)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" shape-rendering="crispEdges">'
            '<rect width="%d" height="%d" fill="#fff"/><path d="%s" fill="#000"/></svg>' % (size, size, size, size, path))
