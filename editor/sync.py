"""EPUB is authoritative. Website formatting can never change the target text."""

import json
import os
import re
import uuid
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops, ImageOps, ImageStat

from editor.book import check, norm, sha
from editor.service import attachments, canonical


@dataclass
class Options:
    profile: str = "Стандартный"
    mode: str = "Синхронизация"
    captions: str = "Абзац"
    titles: bool = True
    moderate: bool = False
    fast: bool = False
    auto: bool = True
    delay: float = 1.0
    threshold: int = 70
    follow: bool = True
    guard: bool = False


def atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with part.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)


def store_json(path, data):
    atomic(path, json.dumps(data, ensure_ascii=False, indent=2).encode())


def digest(o):
    return sha(json.dumps(o, sort_keys=True, ensure_ascii=False).encode())


def names(node):
    if node.get("type") == "image":
        return [v["image"] for v in node["attrs"]["images"]]
    return [s for child in node.get("content", []) for s in names(child)]


def inline(node):
    if node.get("type") == "hardBreak":
        return "\n"
    if node.get("type") == "text":
        return node["text"]
    return "".join(inline(i) for i in node.get("content", []))


def leaves(doc):
    for n in doc.get("content", []):
        if n["type"] in ("paragraph", "heading", "image", "horizontalRule"):
            yield n
        elif n["type"] in ("blockquote", "bulletList", "orderedList", "listItem"):
            yield from leaves(n)
        else:
            raise ValueError("Неизвестный блок сайта — " + str(n["type"]))


def lines(doc, markers=False):
    out = []
    for n in leaves(doc):
        if n["type"] == "image":
            if markers:
                out.append(
                    "▧  "
                    + (n.get("attrs", {}).get("description") or "Иллюстрация")
                    + "   ·   "
                    + ", ".join(x[:10] for x in names(n))
                )
        elif n["type"] == "horizontalRule":
            if markers:
                out.append("─────")
        else:
            out.append(inline(n))
    return out


def paragraph(s, node=None):
    if node and s == inline(node):
        return deepcopy(node)
    out = {"type": "paragraph"}
    if node:
        out = deepcopy(node)
        out.pop("content", None)
    if not s:
        return out
    parts = []
    if node and any(t.get("marks") for t in node.get("content", [])):
        src = inline(node)
        marks = [t.get("marks", []) for t in node.get("content", []) for _ in inline(t)]
        style = [[] for _ in s]
        for op, a, b, x, y in SequenceMatcher(
            None, src, s, autojunk=False
        ).get_opcodes():
            if op == "equal":
                style[x:y] = marks[a:b]
            elif a < b and marks[a:b] and all(m == marks[a] for m in marks[a:b]):
                style[x:y] = [[m for m in marks[a] if m.get("type") != "link"]] * (
                    y - x
                )
        for char, fmt in zip(s, style):
            if parts and parts[-1].get("marks", []) == fmt:
                parts[-1]["text"] += char
            else:
                parts.append(
                    dict(type="text", text=char, **({"marks": fmt} if fmt else {}))
                )
    out["content"] = parts or [{"type": "text", "text": s}]
    return out


def align(old, new):
    a, b = list(map(norm, old)), list(map(norm, new))
    matched = {}
    for op, i, j, x, y in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal" or (op == "replace" and j - i == y - x):
            for k in range(j - i):
                matched[i + k] = x + k
    return matched


def compose(doc, wanted, inserts, rich):
    """Reuse whole formatting containers when their paragraphs stay contiguous."""
    groups = []
    prev = []
    markers = []
    for node in doc["content"]:
        start = len(prev)
        if node["type"] in ("horizontalRule", "image"):
            markers.append((start, node))
            continue
        children = list(leaves({"content": [node]}))
        check(
            not any(
                ch["type"] in ("horizontalRule", "image") or names(ch)
                for ch in children
            ),
            "Вложенный арт или разделитель. Нужна проверка разметки.",
        )
        prev.extend(inline(ch) for ch in children)
        groups.append((start, len(prev), node))
    matched = align(prev, wanted)
    warnings = []

    def gap(idx):
        if idx == 0:
            return 0
        if idx == len(prev):
            return len(wanted)
        if idx in matched:
            return matched[idx]
        return next((matched[j] + 1 for j in range(idx - 1, -1, -1) if j in matched), 0)

    for idx, node in markers:
        if node["type"] == "horizontalRule":
            continue
        elif inserts.get(-1):
            inserts[gap(idx)].append(node)
    inserts.pop(-1, None)
    blocks = {}
    for start, end, node in groups:
        loc = matched.get(start)
        if end == start:
            continue
        if loc is None or any(
            matched.get(j) != loc + j - start
            or (j > start and inserts.get(loc + j - start))
            for j in range(start, end)
        ):
            if node["type"] != "paragraph" or any(
                t.get("marks") for t in node.get("content", [])
            ):
                warnings.append("Изменится структура оформления")
            continue
        copy = deepcopy(node)
        for j, leaf in enumerate(list(leaves({"content": [copy]}))):
            dest = paragraph(wanted[loc + j], leaf)
            leaf.clear()
            leaf.update(dest)
        blocks[loc] = (end - start, copy)
    out = []
    idx = 0
    while idx < len(wanted):
        out.extend(inserts.get(idx, []))
        if idx in blocks:
            length, node = blocks[idx]
            out.append(node)
            idx += length
        else:
            out.append(paragraph(wanted[idx]))
            idx += 1
    out.extend(inserts.get(len(wanted), []))
    result = dict(type="doc", content=out)
    for j, leaf in enumerate(
        x for x in leaves(result) if x["type"] in ("paragraph", "heading")
    ):
        if j in rich and not any(
            "link" in [m.get("type") for m in t.get("marks", [])]
            for t in leaf.get("content", [])
        ):
            leaf["content"] = deepcopy(rich[j])
    check(lines(result) == wanted, "Текст после форматирования отличается от EPUB")
    return result, sorted(set(warnings))


def compare_text(a, b):
    def tokens(ps):
        return re.findall(r"\w+", " ".join(ps).casefold())

    left, right = tokens(a), tokens(b)
    size = max(len(left), len(right), 1)
    words = sum((Counter(left) & Counter(right)).values()) / size
    seq = SequenceMatcher(None, left, right, autojunk=len(left) > 6000).ratio()
    ratio = min(len(left), len(right)) / size
    flags = []
    if ratio < 0.75:
        flags.append("Изменение объёма более 25%")
    if words - seq > 0.24:
        flags.append("Изменился порядок фрагментов")
    for sl, label in [(slice(0, 40), "начало"), (slice(-40, None), "окончание")]:
        if SequenceMatcher(None, left[sl], right[sl]).ratio() < 0.28:
            flags.append("Другое " + label)
    repeats = lambda ps: Counter(norm(x) for x in ps if len(x) > 90)
    prev = repeats(a)
    if any(c > max(1, prev[k]) for k, c in repeats(b).items()):
        flags.append("Повтор длинного абзаца в EPUB")
    return round(100 * (0.35 * words + 0.65 * seq)), flags


def assess(book, n, previous, opts):
    target = book[n].lines
    score, flags = compare_text(previous, target)
    if score < opts.threshold:
        flags.append(f"Сходство ниже {opts.threshold}%")
    risk = 1 if flags else 0
    if score < 65:
        for i in (n - 1, n + 1):
            if i in book and compare_text(previous, book[i].lines)[0] > max(
                80, score + 20
            ):
                flags.append(f"Возможен сдвиг на главу {i}")
                risk = 2
    if score < 30 or len("".join(target)) < 80:
        flags.append("Проверьте соответствие главы")
        risk = 2
    return score, flags, risk


class Media:
    def __init__(self, path):
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)

    def file(self, h):
        check(re.fullmatch("[a-f0-9]{64}", h), "Некорректный ключ арта")
        return self.path / h

    def put(self, raw):
        h = sha(raw)
        p = self.file(h)
        if not p.exists() or sha(p.read_bytes()) != h:
            with Image.open(BytesIO(raw)) as im:
                check(im.width * im.height < 60_000_000, "Слишком большой арт")
                im.verify()
            atomic(p, raw)
        return h

    def get(self, h):
        raw = self.file(h).read_bytes()
        check(sha(raw) == h, "Повреждён файл иллюстрации")
        return raw

    def visual(self, h):
        with Image.open(BytesIO(self.get(h))) as im:
            if getattr(im, "is_animated", False) or "A" in im.getbands():
                return None
            pic = ImageOps.exif_transpose(im).convert("RGB")
            small = pic.convert("L").resize((17, 16), Image.Resampling.LANCZOS)
            bits = 0
            for y in range(16):
                for x in range(16):
                    bits = (bits << 1) | int(
                        small.getpixel((x, y)) > small.getpixel((x + 1, y))
                    )
            return (
                pic.width / pic.height,
                bits,
                pic.resize((256, 256), Image.Resampling.LANCZOS),
            )

    def equivalent(self, old, new):
        if old == new:
            return True
        a = self.visual(old)
        b = self.visual(new)
        if (
            not a
            or not b
            or abs(a[0] / b[0] - 1) > 0.003
            or (a[1] ^ b[1]).bit_count() > 10
        ):
            return False
        return max(ImageStat.Stat(ImageChops.difference(a[2], b[2])).rms) < 3.2


def prepare(book, n, old, media, old_hashes, opts):
    ch = book[n]
    new = deepcopy(old)
    if opts.titles:
        new["name"] = ch.name
    atts = {a["name"]: a for a in old["attachments"]}
    used = set()
    wanted = list(ch.lines)
    inserts = defaultdict(list)
    keys = {}
    art = []
    shift = 0
    if opts.mode == "Без изменений":
        inserts[-1] = True
    else:
        for im in ch.art:
            h = media.put(book.bytes(im["src"]))
            key = keys.get(h)
            if not key:
                key = next((k for k in atts if old_hashes.get(k) == h), None)
                if not key:
                    key = next(
                        (
                            k
                            for k in atts
                            if k not in used
                            and old_hashes.get(k)
                            and media.equivalent(old_hashes[k], h)
                        ),
                        None,
                    )
                if not key:
                    key = "epub:" + h
                    atts[key] = dict(
                        name=key, extension=Path(im["src"]).suffix[1:].lower()
                    )
                keys[h] = key
            used.add(key)
            pos = im["pos"] + shift
            attrs = {"images": [{"image": key}]}
            cap = im["caption"]
            if cap and opts.captions == "Описание":
                attrs["description"] = cap[:350]
            if cap and opts.captions == "Абзац":
                wanted.insert(pos, cap)
                shift += 1
            inserts[pos].append(dict(type="image", attrs=attrs))
            art.append(dict(**im, key=key, hash=h))
        if opts.mode == "Дополнение":
            oldpos = 0
            for node in old["content"]["content"]:
                if node["type"] == "image":
                    keep = [
                        a for a in node["attrs"]["images"] if a["image"] not in used
                    ]
                    if keep:
                        extra = deepcopy(node)
                        extra["attrs"]["images"] = keep
                        inserts[min(oldpos, len(wanted))].append(extra)
                elif node["type"] != "horizontalRule":
                    oldpos += len(lines({"content": [node]}))

    def shifted(pos):
        if opts.mode == "Без изменений" or opts.captions != "Абзац":
            return pos
        return pos + sum(1 for im in ch.art if im["pos"] <= pos and im["caption"])

    for pos in ch.breaks:
        inserts[shifted(pos)].insert(0, {"type": "horizontalRule"})
    doc, warnings = compose(
        old["content"], wanted, inserts, {shifted(pos): v for pos, v in ch.rich.items()}
    )
    new["content"] = doc
    if opts.mode != "Без изменений":
        new["attachments"] = attachments([atts[k] for k in dict.fromkeys(names(doc))])
    check(
        set(names(doc)) <= {a["name"] for a in new["attachments"]},
        "Нет вложения для арта",
    )
    previous = lines(old["content"])
    score, flags, risk = assess(book, n, previous, opts)
    if warnings:
        risk = max(risk, 1)
    deltas = []
    if previous != wanted:
        deltas.append("Текст")
    if old["name"] != new["name"]:
        deltas.append("Название")
    lost = set(names(old["content"])) - set(names(doc))
    added = set(names(doc)) - set(names(old["content"]))
    if added:
        deltas.append(f"Арты +{len(added)}")
    if lost:
        deltas.append(f"Арты −{len(lost)}")
    if not lost and not added and names(old["content"]) != names(doc):
        deltas.append("Порядок артов")
    if not deltas and canonical(old) != canonical(new):
        deltas.append("Оформление")
    return dict(
        old=old,
        new=new,
        media=old_hashes,
        art=art,
        score=score,
        issues=flags + warnings,
        risk=risk,
        changes=deltas,
        options=asdict(opts),
        epub=book.digest,
    )
