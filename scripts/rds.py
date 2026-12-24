"""Minimal reader for R's .rds files (XDR, version 2/3): enough for data frames with list columns."""
import gzip, struct, lzma, bz2

class RObj:
    def __init__(self, t, v, attr=None): self.t, self.v, self.attr = t, v, attr or {}
    def __repr__(self): return 'RObj(%d,%r)' % (self.t, self.v if not isinstance(self.v, list) else '[%d]' % len(self.v))

NA_INT = -2147483648

def read_rds(data):
    if data[:2] == b'\x1f\x8b': data = gzip.decompress(data)
    elif data[:6] == b'\xfd7zXZ\x00': data = lzma.decompress(data)
    elif data[:3] == b'BZh': data = bz2.decompress(data)
    assert data[:2] == b'X\n', 'only XDR format'
    pos = [2]; refs = []
    def i32():
        v = struct.unpack_from('>i', data, pos[0])[0]; pos[0] += 4; return v
    def length():
        n = i32()
        if n == -1: hi, lo = i32(), i32(); n = (hi << 32) + lo
        return n
    ver = i32(); i32(); i32()
    if ver == 3:
        n = i32(); pos[0] += n
    def attrs_from(pl):
        out = {}
        while isinstance(pl, RObj) and pl.t == 2:
            out[pl.v[0]] = pl.v[1]; pl = pl.v[2]
        return out
    def item():
        flags = i32(); t = flags & 0xFF
        has_attr, has_tag = flags & (1 << 9), flags & (1 << 10)
        if t == 254: return None  # NILVALUE
        if t in (253, 242, 241, 251, 252, 250, 247, 248, 249): return None  # envs / special markers
        if t == 255:
            idx = flags >> 8
            if idx == 0: idx = i32()
            return refs[idx - 1]
        if t == 1:  # SYMSXP
            s = item(); refs.append(s); return s
        if t in (2, 6, 17):  # pairlist / LANGSXP / ATTRLISTSXP
            a = item() if has_attr else None
            tag = item() if has_tag else None
            car = item(); cdr = item()
            return RObj(2, [tag, car, cdr])
        if t == 9:  # CHARSXP
            n = i32()
            if n == -1: return None
            s = data[pos[0]:pos[0] + n].decode('utf-8', 'replace'); pos[0] += n; return s
        if t == 4:  # ENVSXP
            ref = RObj(4, None); refs.append(ref)
            i32(); item(); item(); item(); item(); return ref
        if t == 238:  # ALTREP
            info = item(); state = item(); attr = item()
            cls = info.v[1] if isinstance(info, RObj) else None
            if cls == 'compact_intseq':
                n, start, step = state.v[:3]
                return RObj(13, [int(start + k * step) for k in range(int(n))])
            if cls == 'compact_realseq':
                n, start, step = state.v[:3]
                return RObj(14, [start + k * step for k in range(int(n))])
            if cls and cls.startswith('wrap_'):
                x = state.v[0]
                if isinstance(attr, RObj): x.attr.update(attrs_from(attr))
                return x
            if cls == 'deferred_string':
                arg = state.v[0] if isinstance(state, RObj) and state.t == 2 else state
                return RObj(16, [None if v == NA_INT else str(v) for v in arg.v])
            return state
        if t in (10, 13):  # LGLSXP, INTSXP
            n = length(); v = list(struct.unpack_from('>%di' % n, data, pos[0])); pos[0] += 4 * n
            v = [None if x == NA_INT else x for x in v]
        elif t == 14:
            n = length(); v = list(struct.unpack_from('>%dd' % n, data, pos[0])); pos[0] += 8 * n
            v = [None if x != x else x for x in v]
        elif t == 16:  # STRSXP
            n = length(); v = [item() for _ in range(n)]
        elif t in (19, 20):  # VECSXP, EXPRSXP
            n = length(); v = [item() for _ in range(n)]
        elif t == 24:  # RAWSXP
            n = length(); v = data[pos[0]:pos[0] + n]; pos[0] += n
        elif t == 25:  # S4
            v = None
        else:
            raise ValueError('unsupported SEXP type %d at %d' % (t, pos[0]))
        o = RObj(t, v)
        if has_attr: o.attr = attrs_from(item())
        return o
    return item()

def frame_rows(df):
    """Data frame RObj -> list of dicts (list columns stay as RObj)."""
    names = df.attr.get('names').v
    cols = df.v
    n = len(cols[0].v) if cols else 0
    out = []
    for i in range(n):
        r = {}
        for nm, c in zip(names, cols):
            x = c.v[i]
            levels = c.attr.get('levels')
            if levels is not None and isinstance(x, int): x = levels.v[x - 1]
            r[nm] = x
        out.append(r)
    return out
