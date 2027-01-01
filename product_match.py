"""Which product we already have is this? Ranks the catalog against a few typed words, for the
places where a person names something: a photo in After-Live Cleanup, a line of an invoice.
Reads only. Every word counts once; a typo finds the nearest word the catalog uses."""
import difflib, re

_UNIT = re.compile(r"(\d+(?:\.\d+)?)\s*(ml|oz|g|gr|mg|pc|pcs|ct)\b")
_SKIP = {"the", "and", "of", "for", "with", "a", "by", "in"}


def words(s):
    s = _UNIT.sub(r"\1\2", re.sub(r"(?<!\d)\.(?=\d)", "0.", str(s or "").lower().replace("&", " ").replace("'", "").replace("\u2019", "")))
    return [_ml(w) for w in re.findall(r"[^\W_]+(?:\.\d+\w*)?", s) if w not in _SKIP]


def _ml(w):
    """One supplier prints 0.17 oz where another prints 5 ml."""
    return "%gml" % round(float(w[:-2]) * 29.57) if re.fullmatch(r"\d+(\.\d+)?oz", w) and float(w[:-2]) > .03 else w


def _size(w):
    return float(w[:-2]) if re.fullmatch(r"\d+(\.\d+)?ml", w) else 0


def _hit(w, have, text):
    if w in have: return 1.0
    if w[0].isdigit():                           # 5ml is not 15ml, but 3.4 oz (101 ml) is 100 ml
        n = _size(w)
        return 1.0 if n and any(abs(_size(x) - n) <= n * .04 for x in have) else 0.0
    return 0.9 if len(w) >= 3 and w in text else 0.0


def suggest(rows, query, limit=8, least=0.5):
    """rows: dicts with sku, name, barcode, on_hand. Best first; each result adds 'score' (0-1)."""
    q = list(dict.fromkeys(words(query)))
    if not q: return []
    code = str(query).strip().lower()
    cat = []
    for r in rows:
        name = (r["name"] or "").strip()
        if not name: continue
        w = set(words(name)); cat.append((r, w, " ".join(sorted(w))))
    vocab = sorted({x for _, w, _ in cat for x in w if len(x) >= 4 and not x[0].isdigit()})
    near = {}
    for x in q:
        if len(x) >= 4 and not x[0].isdigit() and not any(x in t for _, _, t in cat):
            near[x] = set(difflib.get_close_matches(x, vocab, 4, 0.72))
    out = []
    for r, w, text in cat:
        if code and code in ((r["sku"] or "").lower(), (r["barcode"] or "").lower()): s = 2.0
        else:
            s = sum(0.8 if near.get(x) and near[x] & w else _hit(x, w, text) for x in q) / len(q)
            if s < least: continue
            if sorted(words(r["name"])) == sorted(words(query)): s = 1.5
        stock = r["on_hand"] or 0
        out.append((-round(s, 3), stock <= 0, str(r["sku"]).startswith("NB-"), -stock, len(w), str(r["sku"]), r, s))
    out.sort(key=lambda t: t[:6])
    return [dict(t[6], score=round(min(t[7], 1.0), 2)) for t in out[:limit]]


def similar(rows, name, limit=4):
    """Products a full invoice line may be. Here the line is the long text, so what counts is how
    much of OUR name it holds: 'Glo serum 5ml' is inside 'GLO That Glo Serum Deluxe, 5ml'."""
    have = set(words(name)); text = " ".join(sorted(have)); out = []
    for r in rows:
        q = list(dict.fromkeys(words(r["name"])))
        if len(q) < 2: continue
        s = sum(_hit(x, have, text) for x in q) / len(q)
        sizes = [x for x in q if _size(x)]
        if s < .75 or (sizes and any(_size(x) for x in have) and not any(_hit(x, have, text) for x in sizes)): continue
        out.append((-round(s, 2), (r["on_hand"] or 0) >= 0, r["on_hand"] or 0, str(r["sku"]), r))
    out.sort(key=lambda t: t[:4])
    return [dict(t[4], score=-t[0]) for t in out[:limit]]
