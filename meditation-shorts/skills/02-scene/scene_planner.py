"""
skills/02-scene/scene_planner.py
=================================
scene_data.json → prompts.json

각 장면마다 Gemini에 넘길 영문 이미지 프롬프트를 생성한다.
API 호출 없음 — 프롬프트 조립만 수행.

사용법:
    python skills/02-scene/scene_planner.py \
        --input  meditation-shorts/results/scene_data.json \
        --output meditation-shorts/results/prompts.json \
        --style-guide meditation-shorts/references/style-guide.md
"""

import re
import json
import yaml
import argparse
from pathlib import Path

# ── 한글 톤 컬러 → 영문 ───────────────────────────────────────────────────────
TONE_EN: dict[str, str] = {
    "먹빛 회색":    "ink gray",
    "따뜻한 황토":  "warm ochre",
    "연한 베이지":  "soft beige",
    "희미한 금빛":  "faint gold",
    "따뜻한 황색":  "warm amber",
    "아이보리":     "ivory",
    "은은한 금빛":  "subtle gold",
    "차분한 브라운":"muted brown",
    "순백":         "pure white",
    "황금빛":       "golden yellow",
    "하늘 파랑":    "sky blue",
    "빛의 오렌지":  "luminous orange",
    "딥 네이비":    "deep navy",
    "차가운 회색":  "cold gray",
    "어두운 청록":  "dark teal",
    "희미한 흰빛":  "faint white glow",
    "연한 라벤더":  "soft lavender",
    "오트밀 베이지":"oatmeal beige",
    "흰색":         "white",
    "옅은 세이지 그린": "light sage green",
}

# ── 나레이션 키워드 → 영문 시각 장면 (순서 중요: 앞 항목 우선 매칭) ──────────
VISUAL_LOOKUP: list[tuple[str, str]] = [
    # 위기 / 두려움
    ("폭풍",   "dramatic storm clouds gathering over a vast plain, a single beam of light piercing through"),
    ("두려움", "a lone silhouette standing at the edge of a cliff in a stormy twilight landscape, back to viewer"),
    ("불안",   "wind-swept dry grass under heavy dark clouds, blurred restless horizon"),
    ("밀려오", "dark ocean waves crashing against jagged rocky shore at dusk"),
    ("어둠",   "a narrow stone corridor of darkness with a soft glow at the far end"),
    ("광야",   "vast arid desert stretching to the horizon under a brooding sky"),
    ("고난",   "a lone figure hunched under the weight of an invisible burden on a barren winding path"),
    # 기도 / 공동체
    ("기도",   "a pair of weathered hands clasped together in prayer, warm candlelight glowing behind"),
    ("고백",   "a solitary figure kneeling with head bowed on a stone floor, soft shaft of light from above"),
    ("예배",   "silhouettes of gathered people with hands raised, bathed in warm radiant light"),
    ("함께",   "two silhouettes standing side by side on a hilltop at golden hour, vast sky ahead"),
    ("중보",   "outstretched gentle hands in an offering posture, soft ambient backlight"),
    # 승리 / 하나님의 일
    ("승리",   "a figure standing on a mountaintop with arms open wide, golden sunrise breaking through clouds"),
    ("기적",   "brilliant light rays exploding through parting storm clouds over perfectly still water"),
    ("구원",   "a hand reaching down through divine golden light to lift another outstretched hand"),
    ("찬양",   "silhouettes with arms raised high against a blazing sunrise sky, wide angle"),
    ("충만",   "golden light flooding through a tall doorway into a softly lit darkened room"),
    # 묵상 / 고백
    ("말씀",   "open Bible on a weathered wooden surface, soft morning window light casting long shadows, top-down view"),
    ("성경",   "ancient scripture pages gently lit by diffused window light, flat lay composition"),
    ("묵상",   "a solitary figure seated by a tall window, still mist-covered water outside, quiet morning"),
    ("침묵",   "an empty chair beside a rain-streaked window, quiet interior, negative space"),
    ("경청",   "a person sitting perfectly still, eyes closed, head gently tilted, serene posture"),
    ("마음",   "a small weathered stone heart resting in an open palm, soft diffused natural light"),
    # 하나님 임재
    ("하나님", "ethereal golden light rays breaking through high clouds over a misty valley, divine atmosphere"),
    ("임재",   "luminous golden mist rising slowly from a still forest floor, heavenly glow"),
    ("붙드",   "a strong gentle hand cradling a tiny fragile flame, protective gesture, dark background"),
    ("굳세",   "a lone ancient gnarled tree standing firm against powerful gusting wind and storm"),
    ("도우심", "a guiding silhouetted hand gently extended in offering, warm backlight halo"),
    ("약속",   "two hands reaching toward each other across open empty space, light streaming behind"),
    # 장소 / 시간
    ("이사야", "ancient stone tablet with softly glowing inscription, desert ruins in background"),
    ("새벽",   "misty dawn light slowly illuminating a peaceful valley, first golden rays of sun"),
    ("빛",     "golden light beams streaming through ancient stone archway into open courtyard"),
    ("오늘",   "a new day dawning over a perfectly calm lake, golden sky reflected on still water"),
]

# 장면 레이블 기반 폴백 장면
SCENE_LABEL_DEFAULTS: dict[str, str] = {
    "오프닝":    "wide establishing shot of a dramatic landscape at dusk, emotionally charged atmosphere",
    "본문 낭독": "open sacred scripture on wooden surface lit by a single window, serene stillness, top-down",
    "묵상 포인트":"contemplative silhouette beside a calm window, soft morning light filtering in",
    "마무리":    "soft golden sunrise light washing over a peaceful open landscape, hopeful and still",
    "기도":      "hands gently clasped in prayer on a simple wooden table, warm candlelight",
}

QUALITY_TAGS   = "cinematic, high quality, 4K, award-winning photography"
NO_FACE_NEG    = "face close-up, extreme facial detail, portrait face, cropped face, close-up eyes"
UNIVERSAL_NEG  = "text overlay, watermark, blurry, low resolution, cartoon, anime, oversaturated"
DEFAULT_STYLE  = "묵상/고백"


# ── style-guide.md 파싱 ───────────────────────────────────────────────────────

def load_style_guide(path: Path) -> dict:
    """마크다운 내 ```yaml 블록을 추출해 파싱한다."""
    text = path.read_text(encoding="utf-8")
    m = re.search(r"```yaml\s*(.*?)```", text, re.DOTALL)
    if not m:
        raise ValueError(f"style-guide.md에서 YAML 블록을 찾을 수 없습니다: {path}")
    return yaml.safe_load(m.group(1))["styles"]


def _extract_en(value: str) -> str:
    """'한글 설명 (English content)' 에서 괄호 안 영문만 추출. 없으면 원문."""
    m = re.search(r"\(([^)]+)\)", str(value))
    return m.group(1).strip() if m else str(value).strip()


def get_style_components(theme: str, styles: dict) -> dict:
    """테마별 스타일 컴포넌트를 영문으로 변환. alternatives 포함."""
    entry = styles.get(theme) or styles.get(DEFAULT_STYLE) or {}
    tones = [TONE_EN.get(t, t) for t in (entry.get("tone") or [])]
    return {
        "style":                _extract_en(entry.get("style",    "")),
        "lighting":             _extract_en(entry.get("lighting", "")),
        "angle":                _extract_en(entry.get("angle",    "")),
        "tone":                 tones,
        "negative":             list(entry.get("negative_prompts") or []),
        "angle_alternatives":   [str(a) for a in (entry.get("angle_alternatives")   or [])],
        "lighting_alternatives":[str(a) for a in (entry.get("lighting_alternatives") or [])],
    }


# ── 나레이션 → 시각 장면 ──────────────────────────────────────────────────────

def narration_to_visual(narration: str, label: str) -> str:
    """나레이션에서 키워드를 스캔해 시각 장면 설명을 반환한다."""
    for keyword, visual in VISUAL_LOOKUP:
        if keyword in narration:
            return visual
    for label_key, fallback in SCENE_LABEL_DEFAULTS.items():
        if label_key in label:
            return fallback
    return "a serene and contemplative spiritual scene with soft natural light, vertical composition"


# 레이블별 허용 테마 목록.
# 나레이션 키워드 매칭 결과가 이 목록 안에 있으면 → 그대로 사용
# 밖에 있으면 → 목록 첫 번째 테마로 override
# 공백·슬래시는 매칭 시 무시함
LABEL_THEME_BIAS: dict[str, list[str]] = {
    "오프닝":    ["위기/두려움", "묵상/고백"],
    "본문낭독":  ["기도/공동체", "묵상/고백"],
    "묵상포인트": ["회개/돌이킴", "기도/공동체"],
    "마무리":    ["승리/하나님의 일", "묵상/고백"],
}


def _normalize(s: str) -> str:
    """공백·슬래시 제거 후 소문자화 — 레이블 매칭용."""
    return re.sub(r"[\s/]", "", s).lower()


def _find_bias(label: str) -> list[str] | None:
    """레이블 문자열에서 LABEL_THEME_BIAS 키를 부분 매칭."""
    label_n = _normalize(label)
    for key, bias in LABEL_THEME_BIAS.items():
        if _normalize(key) in label_n:
            return bias
    return None


def pick_primary_theme(
    narration: str, label: str, style_keywords: list[str], styles: dict
) -> tuple[str, str]:
    """
    Returns (theme, reason)

    우선순위 로직:
      1. 나레이션 키워드 매칭 → 후보 테마 선정
      2. 레이블 bias 조회
         a. 매칭 결과가 bias 허용 목록 안 → 그대로 사용
         b. 허용 목록 밖 → bias[0]으로 override
      3. 레이블 bias 없음 → 키워드 매칭 결과 or style_keywords[0]
    """
    # 1. 나레이션 키워드 매칭 — 매칭된 키워드도 함께 기록
    kw_theme: str | None = None
    kw_matched: str | None = None
    for theme in style_keywords:
        entry_kws: list = (styles.get(theme) or {}).get("keywords", [])
        hit = next((kw for kw in entry_kws if kw in narration), None)
        if hit:
            kw_theme, kw_matched = theme, hit
            break

    # 2. 레이블 bias 검사
    bias = _find_bias(label)
    if bias:
        if kw_theme and kw_theme in bias:
            return kw_theme, f"키워드 매칭({kw_matched!r}) → bias 허용 → {kw_theme}"
        override = bias[0]
        if kw_theme:
            return override, (
                f"키워드 매칭({kw_matched!r} → {kw_theme}) "
                f"but bias 불허 → override: {override}"
            )
        return override, f"키워드 매칭 없음, 레이블 bias → {override}"

    # 3. bias 없음
    if kw_theme:
        return kw_theme, f"키워드 매칭({kw_matched!r}) → {kw_theme}"
    fallback = style_keywords[0] if style_keywords else DEFAULT_STYLE
    return fallback, f"매칭 없음, 폴백 → {fallback}"


# ── 구도 중복 방지 ────────────────────────────────────────────────────────────

def resolve_dedup(
    comp: dict,
    scene_id: int,
    prev_angle: str | None,
    prev_lighting: str | None,
) -> tuple[dict, list[str]]:
    """
    직전 씬과 angle / lighting이 동일하면 alternatives에서 미사용 값으로 교체.
    Returns: (수정된 comp 사본, 변경 로그 목록)
    """
    updated = dict(comp)
    logs: list[str] = []

    if prev_angle and updated["angle"] == prev_angle:
        candidates = [a for a in updated["angle_alternatives"] if a != prev_angle]
        if candidates:
            new_angle = candidates[0]
            logs.append(
                f"컷 {scene_id}: angle [{prev_angle}] -> [{new_angle}] (중복 회피)"
            )
            updated["angle"] = new_angle

    if prev_lighting and updated["lighting"] == prev_lighting:
        candidates = [a for a in updated["lighting_alternatives"] if a != prev_lighting]
        if candidates:
            new_lighting = candidates[0]
            logs.append(
                f"컷 {scene_id}: lighting [{prev_lighting}] -> [{new_lighting}] (중복 회피)"
            )
            updated["lighting"] = new_lighting

    return updated, logs


# ── 프롬프트 조립 ─────────────────────────────────────────────────────────────

def assemble_image_prompt(visual: str, comp: dict) -> str:
    tone_str = ", ".join(comp["tone"]) if comp["tone"] else "neutral tones"
    parts = [
        QUALITY_TAGS,
        visual,
        comp["style"],
        comp["lighting"],
        comp["angle"],
        f"color palette: {tone_str}",
        "no human faces in focus",
        "vertical 9:16 composition",
    ]
    return ", ".join(p for p in parts if p)


def assemble_negative_prompt(comp: dict) -> str:
    parts = comp["negative"] + [NO_FACE_NEG, UNIVERSAL_NEG]
    return ", ".join(p for p in parts if p)


# ── 출력 ──────────────────────────────────────────────────────────────────────

def _wrap(text: str, width: int = 74, indent: str = "      ") -> str:
    """쉼표 단위로 width 에 맞춰 줄바꿈."""
    tokens = [t.strip() for t in text.split(",")]
    lines, cur = [], []
    for tok in tokens:
        test = ", ".join(cur + [tok])
        if len(test) > width and cur:
            lines.append(indent + ", ".join(cur) + ",")
            cur = [tok]
        else:
            cur.append(tok)
    if cur:
        lines.append(indent + ", ".join(cur))
    return "\n".join(lines)


def print_prompts(prompts: list[dict]) -> None:
    W = 72
    DBL = "=" * W
    SGL = "-" * W
    print(f"\n{DBL}")
    print("  SCENE PROMPTS SUMMARY")
    print(DBL)
    for p in prompts:
        print(f"\n{SGL}")
        label_line = (
            f"  Cut {p['scene_number']}  [{p['label']}]"
            f"   Theme: {p['style_theme']}   AR: {p['aspect_ratio']}"
        )
        print(label_line)
        print(SGL)
        narr_inline = p["narration"].replace("\n", " / ")
        print(f"  Narration : {narr_inline}")
        print()
        print("  [+] IMAGE PROMPT")
        print(_wrap(p["image_prompt_en"]))
        print()
        print("  [-] NEGATIVE PROMPT")
        print(_wrap(p["negative_prompt_en"]))
    print(f"\n{DBL}\n")


# ── 메인 ─────────────────────────────────────────────────────────────────────

def plan(scene_data: dict, styles: dict) -> list[dict]:
    output = []
    prev_angle:   str | None = None
    prev_lighting: str | None = None

    print("\n[02-scene] 테마 선택 + 구도 중복 방지")
    print("-" * 60)
    for scene in scene_data["scenes"]:
        narration: str  = scene["narration"]
        label: str      = scene["label"]
        kws: list[str]  = scene.get("style_keywords", [DEFAULT_STYLE])

        theme, reason  = pick_primary_theme(narration, label, kws, styles)
        comp           = get_style_components(theme, styles)
        comp, dedup_logs = resolve_dedup(comp, scene["id"], prev_angle, prev_lighting)
        visual         = narration_to_visual(narration, label)

        print(f"  Cut {scene['id']} [{label}]")
        print(f"    => {theme}  /  근거: {reason}")
        for log in dedup_logs:
            print(f"    [구도 조정] {log}")

        prev_angle    = comp["angle"]
        prev_lighting = comp["lighting"]

        output.append({
            "scene_number":       scene["id"],
            "label":              label,
            "narration":          narration,
            "style_theme":        theme,
            "theme_reason":       reason,
            "image_prompt_en":    assemble_image_prompt(visual, comp),
            "negative_prompt_en": assemble_negative_prompt(comp),
            "aspect_ratio":       "9:16",
        })
    print("-" * 60)
    return output


def main():
    ap = argparse.ArgumentParser(description="scene_data.json → prompts.json")
    ap.add_argument("--input",       default="meditation-shorts/results/scene_data.json")
    ap.add_argument("--output",      default="meditation-shorts/results/prompts.json")
    ap.add_argument("--style-guide", default="meditation-shorts/references/style-guide.md")
    args = ap.parse_args()

    scene_data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    styles     = load_style_guide(Path(args.style_guide))

    prompts = plan(scene_data, styles)

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(prompts, ensure_ascii=False, indent=2), encoding="utf-8")

    print_prompts(prompts)
    print(f"[02-scene] 완료: {len(prompts)}개 프롬프트 저장 → {out}")


if __name__ == "__main__":
    main()
