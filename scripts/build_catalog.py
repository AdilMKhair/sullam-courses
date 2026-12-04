#!/usr/bin/env python3
"""يبني catalog.json من ملفات الكورسات في مجلد courses/ ويتحقق منها.

يشغّله GitHub Actions تلقائياً عند رفع أي ملف إلى courses/، فلا تحتاج تشغيله بنفسك.
للتجربة على جهازك:  python scripts/build_catalog.py

روابط الملفات في الفهرس مثبّتة على رقم الـ commit (عند التشغيل في GitHub Actions)،
فلا يقرأ التطبيق نسخة قديمة مخبأة من ملف كورس بعد تحديثه.
"""

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COURSES = ROOT / "courses"
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")


def fail(msg: str) -> None:
    print(f"✗ {msg}")
    sys.exit(1)


def check(course: dict, name: str) -> list[str]:
    """يعيد قائمة بالمشكلات في الكورس (فارغة إذا كان سليماً)."""
    problems = []
    if not ID_PATTERN.match(str(course.get("id", ""))):
        problems.append('الحقل "id" مطلوب: حروف إنجليزية صغيرة وأرقام و - _ فقط (مثل java-basics)')
    if not isinstance(course.get("version"), int) or course["version"] < 1:
        problems.append('الحقل "version" مطلوب: رقم صحيح يبدأ من 1، وزِده عند كل تعديل')
    if not str(course.get("title", "")).strip():
        problems.append('الحقل "title" مطلوب')
    units = course.get("units")
    if not isinstance(units, list) or not units:
        problems.append('الحقل "units" مطلوب ويجب أن يحتوي وحدة واحدة على الأقل')
        return problems

    items = 0
    for ui, unit in enumerate(units, 1):
        for li, lesson in enumerate(unit.get("lessons", []), 1):
            where = f"الوحدة {ui} ← الدرس {li}"
            for ii, it in enumerate(lesson.get("items", []), 1):
                if not str(it.get("term", "")).strip() or not str(it.get("definition", "")).strip():
                    problems.append(f'{where} ← المصطلح {ii}: "term" و "definition" مطلوبان')
                else:
                    items += 1
            for qi, q in enumerate(lesson.get("quiz", []), 1):
                t = q.get("type")
                if t == "tf" and not isinstance(q.get("answer"), bool):
                    problems.append(f'{where} ← السؤال {qi}: "answer" في سؤال صح وخطأ يجب أن يكون true أو false')
                elif t == "mcq":
                    opts = q.get("options", [])
                    if len(opts) < 2 or not isinstance(q.get("answer"), int) or not 0 <= q["answer"] < len(opts):
                        problems.append(f'{where} ← السؤال {qi}: "answer" يجب أن يكون رقم الخيار الصحيح (يبدأ من 0)')
                elif t == "order" and len(q.get("tokens", [])) < 2:
                    problems.append(f'{where} ← السؤال {qi}: سؤال الترتيب يحتاج جزأين على الأقل في "tokens"')
                elif t not in ("tf", "mcq", "order"):
                    problems.append(f'{where} ← السؤال {qi}: النوع يجب أن يكون tf أو mcq أو order')
    if items < 4:
        problems.append("يحتاج الكورس إلى 4 مصطلحات على الأقل")
    return problems


def stats(course: dict) -> dict:
    lessons = [l for u in course["units"] for l in u.get("lessons", []) if l.get("items")]

    def pages(lesson):
        content = lesson.get("content") or []
        if not content:
            return 0
        is_pages = all(isinstance(p, dict) and isinstance(p.get("blocks"), list) for p in content)
        return len(content) if is_pages else 1

    return {
        "units": sum(1 for u in course["units"] if any(l.get("items") for l in u.get("lessons", []))),
        "lessons": len(lessons),
        "items": sum(len(l["items"]) for l in lessons),
        "pages": sum(pages(l) for l in lessons),
        "quiz": sum(len(l.get("quiz", [])) for l in lessons),
    }


def main() -> None:
    repo = os.environ.get("GITHUB_REPOSITORY")  # owner/name، يضبطه GitHub Actions
    sha = os.environ.get("GITHUB_SHA")
    entries, seen, errors = [], {}, False

    for path in sorted(COURSES.glob("*.json")):
        raw = path.read_bytes()
        try:
            course = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            print(f"✗ {path.name}: ليس JSON صالحاً ({e})")
            errors = True
            continue
        problems = check(course, path.name)
        if course.get("id") in seen:
            problems.append(f'المعرّف "{course["id"]}" مستخدم أيضاً في {seen[course["id"]]}')
        if problems:
            errors = True
            print(f"✗ {path.name}:")
            for p in problems:
                print(f"    - {p}")
            continue
        seen[course["id"]] = path.name

        rel = f"courses/{path.name}"
        url = f"https://raw.githubusercontent.com/{repo}/{sha}/{rel}" if repo and sha else rel
        s = stats(course)
        entries.append({
            "id": course["id"],
            "title": course["title"],
            "description": course.get("description", ""),
            "version": course["version"],
            "url": url,
            "emoji": course.get("emoji", "📘"),
            "level": course.get("level", ""),
            "tags": course.get("tags", []),
            "sortOrder": course.get("sortOrder", 100),
            "stats": s,
            "sizeBytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "units": [u.get("title", "") for u in course["units"]],
            "updatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        })
        print(f'✓ {course["id"]} v{course["version"]}: {s["lessons"]} درساً، {s["items"]} مصطلحاً، '
              f'{s["pages"]} صفحة شرح، {s["quiz"]} سؤال فهم')

    if errors:
        fail("أصلح المشكلات أعلاه ثم ارفع الملف مرة أخرى. لم يُحدَّث الفهرس.")

    entries.sort(key=lambda e: (e["sortOrder"], e["title"]))
    catalog = {"schema": 1, "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"), "courses": entries}
    (ROOT / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"✓ catalog.json ({len(entries)} كورس)")


if __name__ == "__main__":
    main()
