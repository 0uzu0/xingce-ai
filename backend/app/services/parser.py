"""Parser for the real xingcezhenti Markdown corpus.

The corpus uses two headings for questions (`##` or `###`), an inline qid in a
<sub> tag, front matter with Chinese keys, and **答案** / **官方解析** markers.
Both `**答案**：B` and `【答案】B` are accepted, as are `**官方解析**` and
`【解析】`, plus Markdown image references `![](images/...)`.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FRONT_MATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)
QUESTION_RE = re.compile(
    r"^#{2,3}\s+第\s*(\d+)\s*题[　\s]*(?:<sub>\s*)?qid\s+(\d+)\s*·\s*(.*?)\s*(?:</sub>)?\s*$",
    re.I,
)
MATERIAL_RE = re.compile(r"^#{2,3}\s+材料\s*(\d+)\s*$")
ANSWER_RE = re.compile(r"^(?:\*\*答案\*\*[：:]|【答案】[：:]?)\s*([A-F]+)")
EXPLANATION_RE = re.compile(r"^(?:\*\*官方解析\*\*|【解析】[：:]?)\s*(.*)$")
IMAGE_MD_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
IMAGE_HTML_RE = re.compile(r"<img\b[^>]*\bsrc=[\"']([^\"']+)[\"'][^>]*>", re.I)
OPTION_RE = re.compile(r"^-\s+\*\*([A-F])\*\*[.．、\s]*(.*?)\s*$")
SEPARATOR_RE = re.compile(r"^\s*(?:---|___|\*\*\*)\s*$")


def norm_text(value: str) -> str:
    value = value.replace("\u3000", " ").replace("\xa0", " ")
    value = re.sub(r"<[^>]+>", "", value)
    return re.sub(r"\s+", " ", value).strip()


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def parse_front_matter(text: str) -> dict[str, str]:
    match = FRONT_MATTER_RE.match(text)
    if not match:
        return {}
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        meta[key.strip()] = value
    return meta


@dataclass
class ParsedQuestion:
    qid: str
    question_no: int
    second_level: str
    stem: str
    options: dict[str, str]
    answer: str
    explanation: str
    material: str = ""
    material_key: str = ""
    section: str = ""
    source_path: str = ""
    images: list[str] = field(default_factory=list)
    normalized_hash: str = ""
    substantive_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "qid": self.qid,
            "question_no": self.question_no,
            "second_level": self.second_level,
            "stem": self.stem.strip(),
            "options": self.options,
            "answer": self.answer,
            "explanation": self.explanation.strip(),
            "material": self.material,
            "material_key": self.material_key,
            "section": self.section,
            "source_path": self.source_path,
            "images": self.images,
            "normalized_hash": self.normalized_hash,
            "substantive_hash": self.substantive_hash,
        }


@dataclass
class ParsedPaper:
    name: str
    region: str
    year: int
    module: str
    source_type: str
    question_count: int
    relative_path: str
    file_sha256: str
    questions: list[ParsedQuestion]
    materials: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "region": self.region,
            "year": self.year,
            "module": self.module,
            "source_type": self.source_type,
            "question_count": self.question_count,
            "relative_path": self.relative_path,
            "file_sha256": self.file_sha256,
            "materials": dict(self.materials),
            "questions": [question.to_dict() for question in self.questions],
        }


def _finalize(question: ParsedQuestion) -> None:
    # Content hash of the question itself. The shared material block is stored
    # and diffed separately (QuestionMaterial) because the same qid can appear
    # in several papers whose material text differs slightly; including it here
    # would make one question look changed on every occurrence.
    normalized = "\n".join(
        [
            norm_text(question.stem),
            "|".join(f"{key}={norm_text(value)}" for key, value in sorted(question.options.items())),
            question.answer.upper(),
            norm_text(question.explanation),
        ]
    )
    question.normalized_hash = sha256_text(normalized)
    # Substantive hash must be occurrence independent: the same qid can appear
    # in several papers, so the source path (and the paper level metadata) must
    # never feed the hash, otherwise one question would look "changed" on every
    # occurrence and the importer would mint a new version each time.
    substantive = "\n".join(
        [
            normalized,
            "|".join(sorted(dict.fromkeys(question.images))),
        ]
    )
    question.substantive_hash = sha256_text(substantive)


def _extract_images(line: str) -> list[str]:
    return IMAGE_MD_RE.findall(line) + IMAGE_HTML_RE.findall(line)


def parse_paper(path: Path, root: Path | None = None) -> ParsedPaper:
    raw = path.read_text(encoding="utf-8")
    meta = parse_front_matter(raw)
    root = root or path.parent
    relative_path = str(path.relative_to(root)).replace("\\", "/")
    questions: list[ParsedQuestion] = []
    materials: dict[int, list[str]] = {}
    current: ParsedQuestion | None = None
    active_material: int | None = None
    section = "stem"

    def finish() -> None:
        nonlocal current
        if current is not None:
            _finalize(current)
            questions.append(current)
            current = None

    for line in raw.splitlines():
        question_match = QUESTION_RE.match(line)
        if question_match:
            finish()
            question_no, qid, second_level = question_match.groups()
            current = ParsedQuestion(
                qid=qid.strip(),
                question_no=int(question_no),
                second_level=norm_text(second_level),
                stem="",
                options={},
                answer="",
                explanation="",
                section="stem",
                source_path=relative_path,
            )
            if active_material is not None:
                block = "\n".join(materials.get(active_material, [])).strip()
                current.material = block
                current.material_key = f"材料 {active_material}" if block else ""
                current.images.extend(_extract_images(block))
            section = "stem"
            continue

        material_match = MATERIAL_RE.match(line)
        if material_match:
            finish()
            active_material = int(material_match.group(1))
            materials.setdefault(active_material, [])
            section = "material"
            continue

        if section == "material":
            if active_material is not None:
                materials[active_material].append(line)
            continue

        if current is None:
            continue

        explanation_match = EXPLANATION_RE.match(line)
        if explanation_match:
            section = "explanation"
            rest = explanation_match.group(1).strip()
            if rest:
                current.explanation += rest + "\n"
            continue
        if SEPARATOR_RE.match(line):
            section = "done"
            continue
        if section == "done":
            continue
        answer_match = ANSWER_RE.match(line)
        if answer_match:
            current.answer = answer_match.group(1).upper()
            continue
        option_match = OPTION_RE.match(line)
        if option_match and section == "stem":
            current.options[option_match.group(1).upper()] = option_match.group(2).strip()
            continue
        current.images.extend(_extract_images(line))
        if section == "explanation":
            current.explanation += line + "\n"
        elif section == "stem":
            current.stem += line + "\n"

    finish()
    material_blocks = {
        f"材料 {number}": "\n".join(lines).strip()
        for number, lines in materials.items()
        if "\n".join(lines).strip()
    }
    count_match = re.search(r"\d+", meta.get("题数", ""))
    year_match = re.search(r"\d{4}", meta.get("年份", ""))
    return ParsedPaper(
        name=meta.get("试卷") or meta.get("名称") or path.stem,
        region=meta.get("地区", ""),
        year=int(year_match.group()) if year_match else 0,
        module=meta.get("模块") or path.parent.name,
        source_type=meta.get("类型", ""),
        question_count=int(count_match.group()) if count_match else len(questions),
        relative_path=relative_path,
        file_sha256=sha256_text(raw),
        questions=questions,
        materials=material_blocks,
    )


def parse_corpus(root: Path) -> list[ParsedPaper]:
    if not root.exists():
        raise FileNotFoundError(f"Question source directory does not exist: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Question source path is not a directory: {root}")
    papers = [
        parse_paper(path, root)
        for path in sorted(root.glob("[0-9][0-9]-*/*.md"))
        # Module README.md files live in the same folders but are documentation,
        # not exam papers; parsing them used to create empty paper rows.
        if path.name.lower() != "readme.md"
    ]
    if not papers:
        raise ValueError(f"No question Markdown files found under {root}")
    return papers


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)
