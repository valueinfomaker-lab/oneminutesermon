"""
core/ingest.py
==============
설교 원고 텍스트를 파싱 → input.md 생성 → Claude API로 스크립트 자동 생성
→ 전체 파이프라인 순서 실행.

사용법:
    # 파일 입력
    python meditation-shorts/core/ingest.py --file raw_sermon.txt

    # 직접 붙여넣기
    python meditation-shorts/core/ingest.py --paste

원고 형식 예시:
    ● 새벽예배말씀 (2026년 4월 6일)
    본문 말씀: 이사야 41:10 (개역개정)
    설교 노트: 두려움을 넘어서 (홍길동 목사)

    하나님은 우리의 두려움 가운데 함께하시며...

    1. 두려움은 자연스러운 감정이지만...
    2. "내가 너와 함께 함이라" ...
    3. 굳세게 하심, 도우심, 붙드심...

    오늘 내가 두려워하는 상황을...

의존 패키지:
    pip install anthropic python-dotenv
"""

import re
import os
import sys
import json
import argparse
import subprocess
from pathlib import Path
from datetime import datetime

try:
    from dotenv import load_dotenv
except ImportError:
    raise SystemExit("[오류] python-dotenv가 없습니다.\n       pip install python-dotenv")

try:
    import anthropic
except ImportError:
    raise SystemExit("[오류] anthropic이 없습니다.\n       pip install anthropic")

# ── 경로 설정 ─────────────────────────────────────────────────────────────────

BASE     = Path("meditation-shorts")
ENV_PATH = BASE / ".env"
INPUT_MD = BASE / "input.md"

PIPELINE: list[dict] = [
    # step 1 은 ingest 자체가 처리
    {"label": "scene_data.json 생성",  "cmd": ["python", str(BASE / "skills/01-parse/parse.py")]},
    {"label": "prompts.json 생성",     "cmd": ["python", str(BASE / "skills/02-scene/scene_planner.py")]},
    {"label": "이미지 생성",            "cmd": ["python", str(BASE / "skills/03-imagegen/imagegen.py")]},
    {"label": "자막 오버레이 완료",     "cmd": ["python", str(BASE / "skills/04-subtitle/subtitle_overlay.py")]},
    {"label": "영상 생성 완료",         "cmd": ["python", str(BASE / "skills/05-video/video_composer.py")]},
]

SCRIPT_SYSTEM_PROMPT = """\
너는 1분 말씀 묵상 숏츠 스크립트 작가야.
설교 노트를 받으면 4컷 구성의 나레이션을 만들어줘.
각 컷은 [장면: 오프닝], [장면: 본문낭독], [장면: 묵상포인트], [장면: 마무리/기도] 태그로 구분.
각 컷 나레이션은 3문장 이내, 묵상을 유도하는 질문이나 고백 형식으로.
출력은 스크립트 텍스트만, 설명 없이.\
"""

CLAUDE_MODEL = "claude-sonnet-4-20250514"


# ════════════════════════════════════════════════════════════════════════════
#  1. 원고 파싱
# ════════════════════════════════════════════════════════════════════════════

def _paragraphs(text: str) -> list[str]:
    """
    헤더(● 접두사)·번호 항목(1.)·불릿(•) 줄을 제외한 일반 문장만 수집.
    빈 줄 구분 없이도 동작한다.
    """
    skip_re = re.compile(r"^[●•]|^\d+\.|^\s*[•\-]")
    body: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if s and not skip_re.match(s):
            body.append(s)
    return body


def parse_sermon(text: str) -> dict:
    """
    설교 원고 텍스트 → 구조화 dict.
    keys: date, title, preacher, scripture_ref, scripture_translation,
          sermon_summary, sermon_points (list), closing_message
    """
    result: dict = {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "title": "",
        "preacher": "",
        "scripture_ref": "",
        "scripture_translation": "개역개정",
        "sermon_summary": "",
        "sermon_points": [],
        "closing_message": "",
    }

    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue

        # ● 새벽예배말씀 (날짜)  — 날짜: "4/6" 또는 "2026년 4월 6일" 모두 처리
        m = re.search(r"새벽예배말씀.*?\((.+?)\)", line)
        if m:
            raw_date = m.group(1).strip()
            # M/D 또는 M월 D일 형식 → YYYY-MM-DD
            short = re.match(r"(\d{1,2})[/월]\s*(\d{1,2})", raw_date)
            if short:
                y = datetime.now().year
                result["date"] = f"{y}-{int(short.group(1)):02d}-{int(short.group(2)):02d}"
            else:
                result["date"] = raw_date
            continue

        # ● 본문 말씀: 사무엘상 7:5~12  (● 접두사 선택적)
        m = re.match(r"[●•]?\s*본문\s*말씀\s*[:：]\s*(.+)", line)
        if m:
            raw = m.group(1).strip()
            t = re.search(r"\(([^)]+)\)", raw)
            if t:
                result["scripture_translation"] = t.group(1).strip()
                result["scripture_ref"] = raw[: t.start()].strip()
            else:
                result["scripture_ref"] = raw
            continue

        # ● 설교 노트: 제목 (설교자)  (● 접두사 선택적)
        m = re.match(r"[●•]?\s*설교\s*노트\s*[:：]\s*(.+?)\s*\((.+?)\)", line)
        if m:
            result["title"]    = m.group(1).strip()
            result["preacher"] = m.group(2).strip()
            continue
        m = re.match(r"[●•]?\s*설교\s*노트\s*[:：]\s*(.+)", line)
        if m:
            result["title"] = m.group(1).strip()
            continue

        # 1. ~ 번호 항목
        m = re.match(r"^(\d+)\.\s+(.+)", line)
        if m:
            result["sermon_points"].append(m.group(2).strip())
            continue

    # 본문 단락: 첫 번째 → sermon_summary, 마지막 → closing_message
    paras = _paragraphs(text)
    if paras:
        result["sermon_summary"] = paras[0]
    if len(paras) > 1:
        result["closing_message"] = paras[-1]

    return result


# ════════════════════════════════════════════════════════════════════════════
#  2. 스크립트 생성 (템플릿 방식 / Claude API 방식)
# ════════════════════════════════════════════════════════════════════════════

def _first_sentence(text: str) -> str:
    """마침표·느낌표·물음표 기준으로 첫 문장을 추출한다. 없으면 전체 반환."""
    m = re.search(r"[^.!?。]+[.!?。]", text)
    return m.group(0).strip() if m else text.strip()


def _last_sentence(text: str) -> str:
    """마침표·느낌표·물음표 기준으로 마지막 문장을 추출한다. 없으면 전체 반환."""
    sentences = re.findall(r"[^.!?。]+[.!?。]", text)
    return sentences[-1].strip() if sentences else text.strip()


def generate_script_template(sermon: dict) -> str:
    """
    파싱된 설교 데이터에서 4컷 나레이션 스크립트를 템플릿으로 생성한다.

    컷 1 [오프닝]      : sermon_summary 첫 문장
    컷 2 [본문낭독]    : sermon_points 1~2번 핵심 문장
    컷 3 [묵상포인트]  : sermon_points 3~4번 핵심 문장
    컷 4 [마무리/기도] : closing_message 마지막 문장 + 묵상 질문
    """
    points = sermon["sermon_points"]

    # 컷 1: 오프닝 — 핵심 메시지 첫 문장
    cut1 = _first_sentence(sermon["sermon_summary"]) if sermon["sermon_summary"] else sermon["title"]

    # 컷 2: 본문낭독 — 포인트 1~2번 (없으면 빈 문자열로 대체)
    p1 = points[0] if len(points) > 0 else ""
    p2 = points[1] if len(points) > 1 else ""
    cut2_parts = [s for s in [p1, p2] if s]
    cut2 = "\n".join(cut2_parts) if cut2_parts else cut1

    # 컷 3: 묵상포인트 — 포인트 3~4번 (없으면 포인트 1~2 재활용)
    p3 = points[2] if len(points) > 2 else p1
    p4 = points[3] if len(points) > 3 else p2
    cut3_parts = [s for s in [p3, p4] if s]
    cut3 = "\n".join(cut3_parts) if cut3_parts else cut2

    # 컷 4: 마무리/기도 — closing_message 마지막 문장 + 묵상 질문
    closing = _last_sentence(sermon["closing_message"]) if sermon["closing_message"] else cut1
    cut4 = f"{closing}\n지금 이 말씀 앞에 나의 삶을 내려놓을 수 있습니까?"

    script = (
        f"[장면: 오프닝]\n{cut1}\n\n"
        f"[장면: 본문낭독]\n{cut2}\n\n"
        f"[장면: 묵상포인트]\n{cut3}\n\n"
        f"[장면: 마무리/기도]\n{cut4}"
    )
    return script


# ── Claude API 방식 (크레딧 충전 후 아래 주석 해제, generate_script_template 호출 교체) ──
# def generate_script(client: anthropic.Anthropic, sermon: dict) -> str:
#     """설교 노트 기반으로 4컷 스크립트를 생성해 반환한다."""
#     user_msg = (
#         f"제목: {sermon['title']}\n"
#         f"본문: {sermon['scripture_ref']}\n\n"
#         f"핵심 메시지: {sermon['sermon_summary']}\n\n"
#         f"주요 포인트:\n"
#         + "\n".join(f"{i+1}. {p}" for i, p in enumerate(sermon["sermon_points"]))
#         + f"\n\n적용: {sermon['closing_message']}"
#     )
#     msg = client.messages.create(
#         model=CLAUDE_MODEL,
#         max_tokens=1024,
#         system=SCRIPT_SYSTEM_PROMPT,
#         messages=[{"role": "user", "content": user_msg}],
#     )
#     return msg.content[0].text.strip()


# ════════════════════════════════════════════════════════════════════════════
#  3. input.md 생성
# ════════════════════════════════════════════════════════════════════════════

def write_input_md(sermon: dict, script: str, path: Path) -> None:
    points_md = "\n".join(
        f"{i+1}. {p}" for i, p in enumerate(sermon["sermon_points"])
    ) or "1.\n2.\n3."

    content = f"""\
# 1분 말씀 묵상 숏츠 입력 템플릿

---

## 설교 제목

{sermon['title']}

---

## 본문

{sermon['scripture_ref']} ({sermon['scripture_translation']})

>

---

## 설교 노트

### 핵심 메시지

{sermon['sermon_summary']}

### 주요 포인트

{points_md}

### 적용

{sermon['closing_message']}

---

## 스크립트

{script}

---

## 메타데이터

- 제작일: {sermon['date']}
- 시리즈:
- 태그:
- 대상: 전체
"""
    path.write_text(content, encoding="utf-8")


# ════════════════════════════════════════════════════════════════════════════
#  4. 파이프라인 실행
# ════════════════════════════════════════════════════════════════════════════

def run_step(step_num: int, total: int, label: str, cmd: list[str]) -> bool:
    """subprocess로 단계를 실행하고 성공 여부를 반환한다."""
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                            errors="replace")
    if result.returncode != 0:
        print(f"  [오류] {label} 실패")
        for line in result.stderr.splitlines()[-10:]:
            print(f"    {line}")
        return False

    # 특수 로그: 이미지 수 / 영상 경로
    extra = ""
    if "imagegen" in " ".join(cmd):
        imgs = list((BASE / "results/images").glob("scene_*.png"))
        extra = f" ({len(imgs)}장)"
    elif "video_composer" in " ".join(cmd):
        vids = sorted((BASE / "results/final").glob("*.mp4"))
        if vids:
            extra = f" -> {vids[-1]}"

    print(f"[{step_num}/{total}] {label} 완료{extra}")
    return True


def run_pipeline() -> None:
    total = len(PIPELINE) + 1   # +1 for input.md step

    for i, step in enumerate(PIPELINE, start=2):
        ok = run_step(i, total, step["label"], step["cmd"])
        if not ok:
            raise SystemExit(f"파이프라인 중단 — {step['label']} 실패")


# ════════════════════════════════════════════════════════════════════════════
#  5. 텍스트 입력
# ════════════════════════════════════════════════════════════════════════════

def read_text_from_file(path: str) -> str:
    p = Path(path)
    if not p.exists():
        raise SystemExit(f"[오류] 파일 없음: {p}")
    return p.read_text(encoding="utf-8")


def read_text_from_paste() -> str:
    print("설교 원고를 붙여넣고 Enter 두 번:")
    lines = []
    blank_count = 0
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line == "":
            blank_count += 1
            if blank_count >= 2:
                break
            lines.append("")
        else:
            blank_count = 0
            lines.append(line)
    return "\n".join(lines)


# ════════════════════════════════════════════════════════════════════════════
#  6. 메인
# ════════════════════════════════════════════════════════════════════════════

def main():
    ap = argparse.ArgumentParser(description="설교 원고 → 숏츠 영상 자동 생성")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--file",  metavar="PATH", help="설교 원고 텍스트 파일")
    group.add_argument("--paste", action="store_true", help="직접 붙여넣기 모드")
    args = ap.parse_args()

    # API 키 로드 (현재는 템플릿 모드 — Claude API 미사용)
    load_dotenv(str(ENV_PATH), override=True)
    # api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    # if not api_key:
    #     raise SystemExit(
    #         f"[오류] ANTHROPIC_API_KEY가 없습니다.\n"
    #         f"       {ENV_PATH} 파일에 ANTHROPIC_API_KEY=sk-ant-... 를 추가하세요."
    #     )

    # 텍스트 입력
    raw_text = (
        read_text_from_file(args.file) if args.file
        else read_text_from_paste()
    )
    if not raw_text.strip():
        raise SystemExit("[오류] 원고 텍스트가 비어 있습니다.")

    total_steps = len(PIPELINE) + 1

    # ── Step 1: 파싱 + input.md 생성 ──────────────────────────────────────
    print(f"\n[1/{total_steps}] 원고 파싱 + 스크립트 생성 중...")
    sermon = parse_sermon(raw_text)

    if not sermon["title"]:
        print("  [경고] 제목을 찾지 못했습니다. 기본값 사용.")
        sermon["title"] = "말씀 묵상"

    print(f"  제목   : {sermon['title']}")
    print(f"  본문   : {sermon['scripture_ref']}")
    print(f"  날짜   : {sermon['date']}")
    print(f"  포인트 : {len(sermon['sermon_points'])}개")

    print("  템플릿 스크립트 생성 중...")
    script = generate_script_template(sermon)
    # ── Claude API 사용 시 아래 두 줄로 교체 ──
    # client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY", "").strip())
    # script = generate_script(client, sermon)

    write_input_md(sermon, script, INPUT_MD)
    print(f"[1/{total_steps}] input.md 생성 완료")
    print()

    # ── Step 2~6: 파이프라인 ───────────────────────────────────────────────
    run_pipeline()

    print("\n모든 단계 완료.")


if __name__ == "__main__":
    main()
