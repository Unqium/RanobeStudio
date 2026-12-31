"""Novel Translator 5. Matching and package format compatible with 4.2."""

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from opencc import OpenCC

_OPENCC = OpenCC("t2s")
AD_MARKERS = (
    "溫馨提示",
    "温馨提示",
    "你是真人嗎",
    "你是真人吗",
    "登錄用戶跨設備",
    "登录用户跨设备",
    "本站已經有優化",
    "本站已经有优化",
    "Safari瀏覽器",
    "Safari浏览器",
)

CHAPTER_FILE_RE = re.compile(
    r"(?:^|/)(?:ch)?(\d{4,6})(?:_[^/]*)?\.(?:xhtml|html|htm)$", re.IGNORECASE
)
PART_SUFFIX_RE = re.compile(r"\s*[\(（]\s*[12]\s*/\s*2\s*[\)）]\s*$")
CHAPTER_NAME_RE = re.compile(r"chapter[_ -]?(\d+)", re.IGNORECASE)
WORD_RE = re.compile(r"[0-9A-Za-zА-Яа-яЁё]+")
LOCAL_GLOSSARY_HEADER = "ЛОКАЛЬНЫЙ ГЛОССАРИЙ ДЛЯ ЭТОЙ ГЛАВЫ"
CHINESE_ORIGINAL_HEADER = "КИТАЙСКИЙ ОРИГИНАЛ"


@dataclass(frozen=True)
class ValidationItem:
    original: str
    russian: str
    status: str
    evidence: str = ""


def normalize_ws(s: str) -> str:
    s = s.replace("\u3000", " ")
    s = re.sub(r"[ \t]+", " ", s)
    return s.strip()


def is_ad_paragraph(text: str) -> bool:
    compact = normalize_ws(text)
    if not compact:
        return True
    return any(marker.lower() in compact.lower() for marker in AD_MARKERS)


def clean_title(title: str, chapter_num: int) -> str:
    title = normalize_ws(title)
    title = PART_SUFFIX_RE.sub("", title).strip()

    title = re.sub(
        r"^第?[零〇一二三四五六七八九十百千万两白\d]+\s*(?:[章相]|(?=\s))", "", title
    ).strip(" ：:-—")
    return f"第{chapter_num}章" + (f" {title}" if title else "")


def parse_glossary(raw: str):
    """
    Supports:
    1) current JSON structure: {"progress": {"glossary": [...]}}
    2) top-level list of objects
    3) text lines: original -> rus / original = rus / original<TAB>rus
    """
    raw = raw.lstrip("\ufeff").strip()
    entries = []

    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            if isinstance(data.get("progress"), dict) and isinstance(
                data["progress"].get("glossary"), list
            ):
                entries = data["progress"]["glossary"]
            elif isinstance(data.get("glossary"), list):
                entries = data["glossary"]
            else:
                # Find the first plausible list of glossary objects.
                for v in data.values():
                    if (
                        isinstance(v, list)
                        and v
                        and isinstance(v[0], dict)
                        and ("original" in v[0] or "zh" in v[0])
                    ):
                        entries = v
                        break
        elif isinstance(data, list):
            entries = data
        if (
            isinstance(data, dict)
            and not entries
            and data
            and all(isinstance(s, str) for s in data.values())
        ):
            entries = [{"original": k, "rus": s} for k, s in data.items()]
    except json.JSONDecodeError as exc:
        if raw.startswith(("{", "[")):
            raise ValueError(
                f"Ошибка JSON в строке {exc.lineno}, столбце {exc.colno}."
            ) from exc
        # Simple TXT fallback.
        for num, line in enumerate(raw.splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = re.split(r"\s*(?:->|→|=>|=|\t)\s*", line, maxsplit=1)
            if len(parts) == 2 and parts[0] and parts[1]:
                entries.append({"original": parts[0], "rus": parts[1], "note": ""})
            else:
                raise ValueError(
                    f"Строка {num} глоссария не распознана. Пример записи — 李青 → Ли Цин."
                )

    normalized = []
    for num, e in enumerate(entries, 1):
        if not isinstance(e, dict):
            raise ValueError(f"Проверьте запись глоссария № {num}.")  # noqa: TRY004 - invalid JSON record
        original = str(e.get("original") or e.get("zh") or "").strip()
        rus = str(e.get("rus") or e.get("ru") or "").strip()
        note = " ".join(str(e.get("note") or "").split())
        if not original or not rus:
            raise ValueError(f"В записи № {num} нет оригинала или перевода.")
        normalized.append(
            {
                "original": original,
                "rus": rus,
                "note": note,
                "first_seen": e.get("first_seen"),
                "category": e.get("category"),
            }
        )

    if not normalized:
        raise ValueError(
            "Не удалось найти записи глоссария. Ожидались поля zh/ru или original/rus."
        )

    # Exact matching benefits from checking longer terms first.
    normalized.sort(key=lambda x: len(x["original"]), reverse=True)
    return normalized


def chinese_search_form(text: str) -> str:
    """
    Normalize Traditional -> Simplified for matching with OpenCC.
    The original text/output is never modified.
    """
    return _OPENCC.convert(text)


class GlossaryIndex:
    """Reusable prefix index. Offsets refer to normalized title/body separately."""

    def __init__(self, glossary):
        self.root = {}
        self.items = {}
        for row in glossary:
            key = row["original"]
            if key in self.items:
                if self.items[key]["rus"] != row["rus"]:
                    raise ValueError(f"Два перевода для {key}. Уточните глоссарий.")
                continue
            self.items[key] = row
            forms = [key]
            if len(key) >= 5 and key.startswith("《") and key.endswith("》"):
                forms.append(key[1:-1])
            for form in forms:
                node = self.root
                for c in chinese_search_form(form):
                    node = node.setdefault(c, {})
                node.setdefault(None, []).append((form, key))

    def select(self, body, title="", chapter=None, skip_single_char=True, compact=True):
        counts, in_title, nested, ambiguous, overlaps = {}, set(), {}, set(), set()
        aliases = {}
        suppress_notes = set()
        # Bonus dedications occasionally contain a donor's name identical to a character.
        search_title = re.split(
            r"[（(](?=[^\n]*(?:加更|打赏|感谢))", title, maxsplit=1
        )[0]
        for heading, raw in ((True, search_title), (False, body)):
            text = chinese_search_form(raw)
            right, owner = 0, ""
            for start, char in enumerate(text):
                node = self.root.get(char)
                if not node:
                    continue
                ends = []
                end = start + 1
                while node:
                    if None in node and (not skip_single_char or end - start > 1):
                        choices = node[None]
                        # Prefer an exact spelling over normalized or unwrapped variants.
                        part = raw[start:end] if len(raw) == len(text) else ""

                        def rank(pair, part=part):
                            form, key = pair
                            return (form == part, form == key)

                        best = max(map(rank, choices))
                        keys = {k for f, k in choices if rank((f, k)) == best}
                        if len(keys) == 1:
                            ends.append((end, next(iter(keys))))
                        elif len({self.items[k]["rus"] for k in keys}) == 1:
                            # Equivalent spellings with the same translation need one entry.
                            preferred = min(
                                keys, key=lambda k: (k != text[start:end], k)
                            )
                            aliases.update((k, preferred) for k in keys)
                            if (
                                len(
                                    {
                                        (
                                            self.items[k].get("note", ""),
                                            str(self.items[k].get("first_seen")),
                                        )
                                        for k in keys
                                    }
                                )
                                > 1
                            ):
                                suppress_notes.add(preferred)
                            ends.append((end, preferred))
                        else:
                            ambiguous.update(keys)
                    if end >= len(text):
                        break
                    node = node.get(text[end])
                    end += 1
                for stop, key in reversed(ends):
                    if stop <= right:
                        nested.setdefault(key, owner)
                        if compact:
                            continue
                    else:
                        if start < right:
                            overlaps.add((owner, key))
                        right, owner = stop, key
                    counts[key] = counts.get(key, 0) + 1
                    if heading:
                        in_title.add(key)
        for key, preferred in aliases.items():
            if key != preferred and key in counts:
                counts[preferred] = counts.get(preferred, 0) + counts.pop(key)
                if key in in_title:
                    in_title.remove(key)
                    in_title.add(preferred)
        # first_seen is editorial metadata, not a reliable lower bound on usage.
        early, matches = [], []
        for key in sorted(
            counts, key=lambda k: (k not in in_title, -counts[k], -len(k), k)
        ):
            item = self.items[key]
            if key in suppress_notes:
                item = dict(item, note="")
            first = item.get("first_seen")
            if isinstance(first, str) and first.isdecimal():
                first = int(first)
            if (
                chapter
                and isinstance(first, int)
                and first > chapter
                and item.get("note")
            ):
                early.append(key)
                item = dict(item, note="")
            matches.append(item)
        return matches, {
            "hits": counts,
            "title_hits": sorted(in_title),
            "nested_only": {k: v for k, v in nested.items() if k not in counts},
            "notes_hidden_before_first_seen": early,
            "ambiguous_forms_skipped": sorted(ambiguous),
            "partial_overlaps_kept": sorted(overlaps),
        }


def match_glossary(chapter_text: str, glossary, skip_single_char=True):
    index = glossary if isinstance(glossary, GlossaryIndex) else GlossaryIndex(glossary)
    return index.select(chapter_text, skip_single_char=skip_single_char)[0]


def format_local_glossary(matches, include_notes=True):
    lines = []
    for item in matches:
        line = f"{item['original']} → {item['rus']}"
        if include_notes and item.get("note"):
            line += f" | {item['note']}"
        lines.append(line)
    return "\n".join(lines)


def take_last_words(text, limit):
    """Return a readable tail containing at most ``limit`` whitespace words."""
    if limit <= 0:
        return ""
    words = list(re.finditer(r"\S+", text))
    if len(words) <= limit:
        return text.strip()
    return text[words[-limit].start() :].strip()


def find_previous_translation(output_dir, chapter_num):
    """Find chapter N-1 Russian TXT using the established project naming scheme."""
    if chapter_num <= 1:
        return None
    root = Path(output_dir)
    previous = chapter_num - 1
    candidates = [
        root / f"chapter_{previous:04d}_package_ru.txt",
        root / f"chapter_{previous:04d}_ru.txt",
        root / f"chapter_{previous}_package_ru.txt",
        root / f"chapter_{previous}_ru.txt",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    # Tolerate extra words in a filename but never select reports or packages without RU.
    for candidate in sorted(root.glob("*.txt")):
        name = candidate.stem.lower()
        match = CHAPTER_NAME_RE.search(name)
        if not match or int(match.group(1)) != previous:
            continue
        if "validation_report" in name or not re.search(r"(?:^|_)ru(?:_|$)", name):
            continue
        return candidate
    return None


def build_package(
    prompt_text,
    title,
    chapter_body,
    matches,
    include_notes=True,
    story_state="",
    previous_context="",
    previous_chapter=None,
):
    local = format_local_glossary(matches, include_notes=include_notes)
    sections = [prompt_text.rstrip()]
    if story_state.strip():
        sections.append(
            "=" * 72
            + "\nSTORY STATE — ТЕКУЩЕЕ СОСТОЯНИЕ СЮЖЕТА\n"
            + "=" * 72
            + "\n"
            + story_state.strip()
        )
    if previous_context.strip():
        chapter_label = f" (ГЛАВА {previous_chapter})" if previous_chapter else ""
        sections.append(
            "=" * 72
            + f"\nКОНТЕКСТ ПРЕДЫДУЩЕЙ ГЛАВЫ{chapter_label}\n"
            + "=" * 72
            + "\n"
            + "Используй этот фрагмент только для связности, местоимений и продолжения сцены. "
            "Не переводи его повторно и не включай в результат.\n\n"
            + previous_context.strip()
        )
    sections.append(
        "=" * 72
        + "\nЛОКАЛЬНЫЙ ГЛОССАРИЙ ДЛЯ ЭТОЙ ГЛАВЫ\n"
        + "=" * 72
        + "\n"
        + (local if local else "[Совпадений в глоссарии не найдено]")
        + "\n\n"
        + "=" * 72
        + "\nКИТАЙСКИЙ ОРИГИНАЛ\n"
        + "=" * 72
        + "\n\n"
        + title
        + "\n\n"
        + chapter_body
    )
    return "\n\n".join(sections) + "\n"


def read_txt_flexibly(path):
    """Read normal Windows text files without changing them."""
    raw = Path(path).read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            pass
    raise ValueError("Сохраните текст в UTF-8.")


def extract_package_glossary(package_text):
    """Extract only the V1 local-glossary block; ignore prompt and Chinese body."""
    start = package_text.rfind(LOCAL_GLOSSARY_HEADER)
    end = package_text.find(CHINESE_ORIGINAL_HEADER, start + 1)
    if start < 0 or end < 0 or end <= start:
        raise ValueError(
            "В тексте главы не найдены разделы локального глоссария и китайского оригинала."
        )

    block = package_text[start + len(LOCAL_GLOSSARY_HEADER) : end]
    terms = []
    seen = set()
    for raw_line in block.splitlines():
        line = raw_line.strip()
        if not line or set(line) == {"="} or line.startswith("["):
            continue
        parts = re.split(r"\s*(?:→|->|=>|=|\t)\s*", line, maxsplit=1)
        if len(parts) != 2:
            continue
        original = parts[0].strip()
        russian = parts[1].split("|", 1)[0].strip()
        if not original or not russian:
            continue
        key = (original, russian)
        if key not in seen:
            terms.append({"original": original, "rus": russian})
            seen.add(key)

    if not terms:
        raise ValueError("В локальном глоссарии главы нет терминов для проверки.")
    return terms


def normalize_russian(text):
    text = unicodedata.normalize("NFKC", text).lower().replace("ё", "е")
    return " ".join(WORD_RE.findall(text))


def russian_stem(word):
    """Conservative suffix removal for flagging likely Russian inflections."""
    word = normalize_russian(word)
    if len(word) <= 3:
        return word
    endings = (
        "иями",
        "ями",
        "ами",
        "его",
        "ого",
        "ему",
        "ому",
        "ыми",
        "ими",
        "ией",
        "иях",
        "ах",
        "ях",
        "ов",
        "ев",
        "ом",
        "ем",
        "ам",
        "ям",
        "ую",
        "юю",
        "ая",
        "яя",
        "ое",
        "ее",
        "ый",
        "ий",
        "ой",
        "ью",
        "ия",
        "ию",
        "ие",
        "ы",
        "и",
        "а",
        "я",
        "у",
        "ю",
        "е",
        "о",
    )
    for ending in endings:
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            return word[: -len(ending)]
    return word


def find_inflected_phrase(expected, translation):
    expected_words = normalize_russian(expected).split()
    translation_words = normalize_russian(translation).split()
    if not expected_words:
        return ""
    expected_stems = [russian_stem(word) for word in expected_words]
    width = len(expected_words)
    for index in range(len(translation_words) - width + 1):
        window = translation_words[index : index + width]
        window_stems = [russian_stem(word) for word in window]
        matches = []
        for wanted, actual in zip(expected_stems, window_stems):
            same = wanted == actual
            close = min(len(wanted), len(actual)) >= 4 and (
                wanted.startswith(actual) or actual.startswith(wanted)
            )
            matches.append(same or close)
        if all(matches):
            candidate = " ".join(window)
            if candidate != normalize_russian(expected):
                return candidate
    return ""


def validate_translation(terms, translation_text):
    normalized_translation = normalize_russian(translation_text)
    results = []
    for term in terms:
        expected = normalize_russian(term["rus"])
        exact = bool(expected) and bool(
            re.search(
                r"(?<!\w)" + re.escape(expected) + r"(?!\w)", normalized_translation
            )
        )
        if exact:
            results.append(
                ValidationItem(term["original"], term["rus"], "found", term["rus"])
            )
            continue
        evidence = find_inflected_phrase(term["rus"], translation_text)
        status = "likely" if evidence else "review"
        results.append(ValidationItem(term["original"], term["rus"], status, evidence))
    return results


def find_matching_package(translation_path):
    """Prefer the exact V1 naming pair, then fall back to the chapter number."""
    translation_path = Path(translation_path)
    stem = translation_path.stem
    candidates = []
    if re.search(r"_package_ru$", stem, re.IGNORECASE):
        candidates.append(
            translation_path.with_name(
                re.sub(r"_ru$", "", stem, flags=re.IGNORECASE) + ".txt"
            )
        )
    if re.search(r"_ru$", stem, re.IGNORECASE):
        base = re.sub(r"_ru$", "", stem, flags=re.IGNORECASE)
        candidates.extend(
            [
                translation_path.with_name(base + ".txt"),
                translation_path.with_name(base + "_package.txt"),
            ]
        )
    chapter_match = CHAPTER_NAME_RE.search(stem)
    if chapter_match:
        number = int(chapter_match.group(1))
        candidates.extend(
            [
                translation_path.parent / f"chapter_{number:04d}_package.txt",
                translation_path.parent / f"chapter_{number}_package.txt",
            ]
        )
    for candidate in candidates:
        if candidate.is_file() and candidate.resolve() != translation_path.resolve():
            return candidate
    return None


def build_validation_report(translation_path, package_path, results):
    chapter_match = CHAPTER_NAME_RE.search(Path(translation_path).stem)
    chapter = str(int(chapter_match.group(1))) if chapter_match else "не определена"
    counts = {
        name: sum(item.status == name for item in results)
        for name in ("found", "likely", "review")
    }
    headings = {
        "review": "ТРЕБУЕТ ПРОВЕРКИ",
        "likely": "ВЕРОЯТНО НАЙДЕНО",
        "found": "НАЙДЕНО",
    }
    icons = {"review": "[!]", "likely": "[?]", "found": "[OK]"}
    lines = [
        "RANOBE STUDIO — ОТЧЁТ ПО ТЕРМИНОЛОГИИ",
        f"Глава: {chapter}",
        f"Перевод: {Path(translation_path).name}",
        f"Задание: {Path(package_path).name}",
        "",
        f"Всего терминов: {len(results)}",
        f"Найдено: {counts['found']}",
        f"Вероятно найдено: {counts['likely']}",
        f"Требует проверки: {counts['review']}",
        "",
    ]
    for status in ("review", "likely", "found"):
        group = [item for item in results if item.status == status]
        if not group:
            continue
        lines.append(f"=== {headings[status]} ({len(group)}) ===")
        for item in group:
            suffix = (
                f" — возможная форма: «{item.evidence}»" if status == "likely" else ""
            )
            lines.append(f"{icons[status]} {item.original} → {item.russian}{suffix}")
        lines.append("")
    lines.extend(
        [
            "Программа не изменяла перевод и не выполняла автозамен.",
            "Пункты [?] и [!] предназначены для ручной проверки.",
        ]
    )
    return "\n".join(lines)
