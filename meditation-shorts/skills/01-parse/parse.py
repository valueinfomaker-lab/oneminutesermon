"""
skills/01-parse/parse.py
========================
input.md를 파싱하여 scene_data.json으로 출력한다.

사용법:
    python skills/01-parse/parse.py \
        --input meditation-shorts/input.md \
        --output meditation-shorts/results/scene_data.json
"""

import re
import json
import argparse
from pathlib import Path

# ── 스타일 가이드 키워드 매핑 ─────────────────────────────────────────────────
STYLE_KEYWORDS: dict[str, list[str]] = {
    "회개/돌이킴":     ["회개", "돌이킴", "회복", "용서", "죄", "돌아옴", "뉘우침"],
    "기도/공동체":     ["기도", "공동체", "예배", "함께", "모임", "손을 잡다", "교회", "중보"],
    "승리/하나님의 일": ["승리", "하나님의 일", "기적", "구원", "영광", "찬양", "넘치다", "충만"],
    "위기/두려움":     ["위기", "두려움", "폭풍", "어둠", "광야", "고난", "시험", "걱정", "불안"],
    "묵상/고백":       ["묵상", "고백", "침묵", "말씀", "읽다", "경청", "내면", "조용히", "성경"],
}
DEFAULT_STYLE = "묵상/고백"


# ── 파싱 헬퍼 ─────────────────────────────────────────────────────────────────

def _extract_section(text: str, header: str) -> str:
    """## header 와 다음 ## 사이의 내용을 반환한다. 구분선(---) 제거."""
    pattern = rf"##\s+{re.escape(header)}\s*\n(.*?)(?=\n##\s|\Z)"
    m = re.search(pattern, text, re.DOTALL)
    if not m:
        return ""
    # 앞뒤 구분선 및 공백 제거
    content = m.group(1)
    content = re.sub(r"^\s*---+\s*", "", content)
    content = re.sub(r"\s*---+\s*$", "", content)
    return content.strip()


def _strip_comments(text: str) -> str:
    """HTML 주석 제거."""
    return re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL).strip()


def parse_title(text: str) -> str:
    raw = _extract_section(text, "설교 제목")
    return _strip_comments(raw)


def parse_scripture(text: str) -> dict:
    raw = _strip_comments(_extract_section(text, "본문"))
    # blockquote 인용 텍스트 추출
    quote_lines = [ln.lstrip("> ").strip() for ln in raw.splitlines() if ln.strip().startswith(">")]
    non_quote_lines = [ln.strip() for ln in raw.splitlines()
                       if ln.strip() and not ln.strip().startswith(">")]

    scripture_text = " ".join(quote_lines)

    # 참조 & 번역본 파싱: "이사야 41:10 (개역개정)" 형태
    ref_line = " ".join(non_quote_lines)
    ref_match = re.search(r"(.+?)\s*\(([^)]+)\)", ref_line)
    if ref_match:
        reference = ref_match.group(1).strip()
        translation = ref_match.group(2).strip()
    else:
        reference = ref_line
        translation = ""

    return {"reference": reference, "translation": translation, "text": scripture_text}


def parse_sermon_notes(text: str) -> dict:
    raw = _strip_comments(_extract_section(text, "설교 노트"))

    # ### 서브섹션 사이 내용만 추출 (다음 ### 이전까지)
    def _sub(text: str, header: str) -> str:
        pat = rf"###\s+{re.escape(header)}\s*\n(.*?)(?=\n###\s|\Z)"
        sm = re.search(pat, text, re.DOTALL)
        return sm.group(1).strip() if sm else ""

    core = _strip_comments(_sub(raw, "핵심 메시지"))
    application = _strip_comments(_sub(raw, "적용"))

    # 주요 포인트: 번호 목록 파싱
    points_raw = _sub(raw, "주요 포인트") if "### 주요 포인트" in raw else ""
    points = [
        re.sub(r"^\d+\.\s*", "", ln).strip()
        for ln in points_raw.splitlines()
        if re.match(r"^\d+\.", ln.strip())
    ]
    points = [p for p in points if p]

    return {"core_message": core, "points": points, "application": application}


def parse_script_scenes(text: str) -> list[dict]:
    """
    [장면: 레이블] 태그를 기준으로 컷을 분리한다.
    반환: [{"id": int, "label": str, "narration": str}, ...]
    """
    raw = _strip_comments(_extract_section(text, "스크립트"))
    # [장면: ...] 태그로 split
    pattern = r"\[장면\s*:\s*([^\]]+)\]"
    parts = re.split(pattern, raw)

    scenes = []
    # parts = [pre_text, label1, narration1, label2, narration2, ...]
    for i in range(1, len(parts), 2):
        label = parts[i].strip()
        narration = parts[i + 1].strip() if i + 1 < len(parts) else ""
        narration = re.sub(r"\n{2,}", "\n", narration).strip()
        scenes.append({"id": len(scenes) + 1, "label": label, "narration": narration})

    return scenes


def parse_metadata(text: str) -> dict:
    raw = _strip_comments(_extract_section(text, "메타데이터"))
    result: dict = {}
    for line in raw.splitlines():
        m = re.match(r"-\s+(.+?)\s*:\s*(.*)", line)
        if not m:
            continue
        key_raw, value = m.group(1).strip(), m.group(2).strip()
        key_map = {
            "제작일": "date", "시리즈": "series",
            "태그": "tags", "대상": "audience",
        }
        key = key_map.get(key_raw, key_raw)
        if key == "tags":
            value = [t.strip() for t in re.split(r"[,，]", value) if t.strip()]
        result[key] = value
    return result


# ── 키워드 매핑 ───────────────────────────────────────────────────────────────

def _collect_all_text(*texts: str) -> str:
    return " ".join(texts)


def map_keywords(narration: str, notes: dict) -> list[str]:
    """장면 나레이션 + 설교 노트 전문을 합쳐 스타일 키워드를 탐색한다."""
    notes_text = " ".join([
        notes.get("core_message", ""),
        " ".join(notes.get("points", [])),
        notes.get("application", ""),
    ])
    corpus = _collect_all_text(narration, notes_text)

    matched = [
        category
        for category, kws in STYLE_KEYWORDS.items()
        if any(kw in corpus for kw in kws)
    ]
    return matched if matched else [DEFAULT_STYLE]


# ── 메인 ─────────────────────────────────────────────────────────────────────

def parse(input_path: Path) -> dict:
    text = input_path.read_text(encoding="utf-8")

    title = parse_title(text)
    scripture = parse_scripture(text)
    sermon_notes = parse_sermon_notes(text)
    scenes_raw = parse_script_scenes(text)
    metadata = parse_metadata(text)

    # 각 장면에 키워드 매핑
    scenes = []
    for scene in scenes_raw:
        keywords = map_keywords(scene["narration"], sermon_notes)
        scenes.append({**scene, "style_keywords": keywords})

    return {
        "title": title,
        "scripture": scripture,
        "sermon_notes": sermon_notes,
        "scenes": scenes,
        "metadata": metadata,
    }


def main():
    parser = argparse.ArgumentParser(description="input.md → scene_data.json")
    parser.add_argument("--input",  default="meditation-shorts/input.md",
                        help="입력 마크다운 파일 경로")
    parser.add_argument("--output", default="meditation-shorts/results/scene_data.json",
                        help="출력 JSON 파일 경로")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)

    if not input_path.exists():
        raise FileNotFoundError(f"입력 파일을 찾을 수 없습니다: {input_path}")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    data = parse(input_path)
    output_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[01-parse] 완료: {len(data['scenes'])}개 장면 → {output_path}")
    for s in data["scenes"]:
        print(f"  컷 {s['id']} [{s['label']}] → {s['style_keywords']}")


if __name__ == "__main__":
    main()
