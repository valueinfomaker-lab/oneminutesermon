"""
skills/04-subtitle/subtitle_overlay.py
=======================================
각 씬 이미지에 나레이션 자막을 오버레이한다.

입력: results/images/scene_0{1..4}.png  +  results/prompts.json
출력: results/subtitled/scene_0{1..4}.png

자막 스펙:
  - 위치    : 하단 중앙, 이미지 하단에서 10% 위
  - 폰트    : 맑은 고딕 Bold → 맑은 고딕 → Hancom Gothic → 굴림 순 자동 탐지
  - 폰트 크기: 이미지 너비 × 4.5%
  - 색상    : 흰색 (#FFFFFF)
  - 배경 박스: 반투명 검정 (alpha 128 = 50%), 라인별 패딩 적용
  - 줄바꿈  : 기존 \\n 우선, 이후 15자 초과 줄은 추가 분할

사용법:
    python skills/04-subtitle/subtitle_overlay.py \
        --prompts  meditation-shorts/results/prompts.json \
        --imgdir   meditation-shorts/results/images \
        --outdir   meditation-shorts/results/subtitled

의존 패키지:
    pip install Pillow
"""

import json
import argparse
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    raise SystemExit("[오류] Pillow 패키지가 없습니다.\n       pip install Pillow")


# ── 한글 폰트 탐색 ────────────────────────────────────────────────────────────

FONT_CANDIDATES = [
    "C:/Windows/Fonts/malgunbd.ttf",         # 맑은 고딕 Bold   (1순위)
    "C:/Windows/Fonts/malgun.ttf",           # 맑은 고딕 Regular
    "C:/Windows/Fonts/Hancom Gothic Bold.ttf",
    "C:/Windows/Fonts/Hancom Gothic Regular.ttf",
    "C:/Windows/Fonts/HanSantteutDotum-Bold.ttf",
    "C:/Windows/Fonts/HanSantteutDotum-Regular.ttf",
    "C:/Windows/Fonts/gulim.ttc",            # 굴림 (폴백)
    "C:/Windows/Fonts/batang.ttc",           # 바탕 (최후 폴백)
    # macOS / Linux 폴백
    "/System/Library/Fonts/AppleSDGothicNeo-Bold.ttc",
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
]


def find_korean_font(size: int) -> ImageFont.FreeTypeFont:
    """사용 가능한 첫 번째 한글 폰트를 반환. 없으면 Pillow 기본 폰트."""
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            print(f"  [폰트] {path}")
            return ImageFont.truetype(path, size)
    print("  [경고] 한글 폰트 없음 — Pillow 기본 폰트 사용 (한글 깨질 수 있음)")
    return ImageFont.load_default()


# ── 텍스트 줄바꿈 ─────────────────────────────────────────────────────────────

def wrap_text(text: str, max_chars: int = 13) -> list[str]:
    """
    1. 기존 \\n으로 먼저 분리
    2. 각 줄을 띄어쓰기 단위로 순회하며,
       현재 줄에 다음 단어를 추가했을 때 max_chars 초과 → 새 줄 시작
    예) "지금 두려움이 밀려오고 있나요?" → ["지금 두려움이 밀려오고", "있나요?"]
    """
    lines: list[str] = []
    for raw_line in text.split("\n"):
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        words = raw_line.split(" ")
        current = ""
        for word in words:
            if not word:
                continue
            candidate = (current + " " + word).strip() if current else word
            if current and len(candidate) > max_chars:
                lines.append(current)
                current = word
            else:
                current = candidate
        if current:
            lines.append(current)
    return lines if lines else [""]


# ── 자막 렌더링 ───────────────────────────────────────────────────────────────

PAD_H_RATIO = 0.6   # 수평 패딩 = font_size × 배율
PAD_V_RATIO = 0.35  # 수직 패딩 = font_size × 배율
LINE_GAP_RATIO = 0.2  # 줄 간격 = font_size × 배율


def draw_subtitle(image: Image.Image, lines: list[str], font: ImageFont.FreeTypeFont) -> Image.Image:
    """
    이미지 위에 자막 박스를 그린 뒤 합성한 이미지를 반환한다.
    원본 이미지는 변경하지 않는다.
    """
    img = image.convert("RGBA")
    w, h = img.size

    draw_measure = ImageDraw.Draw(img)
    font_size    = font.size if hasattr(font, "size") else 20

    pad_h  = int(font_size * PAD_H_RATIO)
    pad_v  = int(font_size * PAD_V_RATIO)
    gap    = int(font_size * LINE_GAP_RATIO)

    # 각 줄의 픽셀 크기 측정
    line_bboxes = [draw_measure.textbbox((0, 0), line, font=font) for line in lines]
    line_widths  = [bb[2] - bb[0] for bb in line_bboxes]
    line_heights = [bb[3] - bb[1] for bb in line_bboxes]

    max_line_w = max(line_widths)  if line_widths  else 0
    total_text_h = sum(line_heights) + gap * (len(lines) - 1)

    box_w = max_line_w + pad_h * 2
    box_h = total_text_h + pad_v * 2

    # 박스 위치: 수평 중앙, 하단에서 10% 위
    box_x = (w - box_w) // 2
    box_y = int(h * 0.90) - box_h

    # 반투명 검정 박스 레이어 (RGBA)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)
    ov_draw.rectangle(
        [box_x, box_y, box_x + box_w, box_y + box_h],
        fill=(0, 0, 0, 128),    # alpha 128 = 50%
    )
    img = Image.alpha_composite(img, overlay)

    # 텍스트 렌더링
    txt_draw = ImageDraw.Draw(img)
    cursor_y = box_y + pad_v

    for i, line in enumerate(lines):
        lw = line_widths[i]
        lh = line_heights[i]
        text_x = (w - lw) // 2
        txt_draw.text((text_x, cursor_y), line, font=font, fill=(255, 255, 255, 255))
        cursor_y += lh + gap

    return img.convert("RGB")


# ── 씬 처리 ───────────────────────────────────────────────────────────────────

def process_scene(
    scene_num: int,
    narration: str,
    img_dir: Path,
    out_dir: Path,
    font: ImageFont.FreeTypeFont,
    total: int,
) -> bool:
    in_path  = img_dir / f"scene_{scene_num:02d}.png"
    out_path = out_dir / f"scene_{scene_num:02d}.png"

    if not in_path.exists():
        print(f"  [건너뜀] 이미지 없음: {in_path}")
        return False

    image = Image.open(in_path)
    lines = wrap_text(narration, max_chars=15)
    result = draw_subtitle(image, lines, font)
    result.save(out_path, format="PNG")

    print(f"  컷 {scene_num}/{total} 자막 완료 - {out_path.name}  ({len(lines)}줄)")
    return True


# ── 메인 ─────────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description="이미지 + narration → 자막 오버레이")
    ap.add_argument("--prompts", default="meditation-shorts/results/prompts.json")
    ap.add_argument("--imgdir",  default="meditation-shorts/results/images")
    ap.add_argument("--outdir",  default="meditation-shorts/results/subtitled")
    args = ap.parse_args()

    prompts_path = Path(args.prompts)
    img_dir      = Path(args.imgdir)
    out_dir      = Path(args.outdir)

    if not prompts_path.exists():
        raise SystemExit(f"[오류] prompts.json 없음: {prompts_path}")
    if not img_dir.exists():
        raise SystemExit(f"[오류] 이미지 폴더 없음: {img_dir}")

    out_dir.mkdir(parents=True, exist_ok=True)

    prompts: list[dict] = json.loads(prompts_path.read_text(encoding="utf-8"))
    total = len(prompts)

    # 이미지 너비 기준 폰트 크기 계산 (첫 번째 이미지 참조)
    sample_img_path = img_dir / f"scene_01.png"
    if sample_img_path.exists():
        sample_w = Image.open(sample_img_path).width
    else:
        sample_w = 576   # 기본값 (Pollinations 출력 너비)
    font_size = max(16, int(sample_w * 0.045))

    print(f"[04-subtitle] 폰트 크기: {font_size}px  /  이미지 너비: {sample_w}px")
    font = find_korean_font(font_size)
    print(f"[04-subtitle] {total}개 씬 처리 시작")
    print("-" * 50)

    success = 0
    for item in prompts:
        ok = process_scene(
            scene_num = item["scene_number"],
            narration = item["narration"],
            img_dir   = img_dir,
            out_dir   = out_dir,
            font      = font,
            total     = total,
        )
        if ok:
            success += 1

    print("-" * 50)
    print(f"[04-subtitle] 완료  {success}/{total}개  ->  {out_dir}")


if __name__ == "__main__":
    main()
