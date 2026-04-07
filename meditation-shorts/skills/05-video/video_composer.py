"""
skills/05-video/video_composer.py
==================================
자막 합성 이미지에 Ken Burns 효과를 적용하고 영상으로 합성한다.

입력 : results/subtitled/scene_0{1..N}.png  +  results/prompts.json (컷 수 참조)
출력 : results/final/meditation_YYYYMMDD.mp4

영상 스펙:
  - 해상도  : 1080 × 1920  (9:16 세로형)
  - FPS     : 30
  - 씬 길이 : 자동 계산 (MAX 58초 기준, 컷당 최대 12초)
  - 전환    : 크로스페이드 0.5초
  - Ken Burns: 줌인 1.0x → 1.05x (씬 길이 동안, 중앙 기준)
  - 인트로  : 첫 컷 페이드인 0.5초
  - 아웃트로: 마지막 컷 페이드아웃 1.0초

사용법:
    python skills/05-video/video_composer.py \\
        --prompts meditation-shorts/results/prompts.json \\
        --imgdir  meditation-shorts/results/subtitled \\
        --outdir  meditation-shorts/results/final

의존 패키지:
    pip install moviepy Pillow
"""

import argparse
import glob
from datetime import datetime
from pathlib import Path

import numpy as np

try:
    from PIL import Image as PILImage
except ImportError:
    raise SystemExit("[오류] Pillow가 없습니다.\n       pip install Pillow")

try:
    from moviepy.editor import VideoClip, concatenate_videoclips
except ImportError:
    raise SystemExit("[오류] moviepy가 없습니다.\n       pip install moviepy")

# ── 설정 ─────────────────────────────────────────────────────────────────────

MAX_DURATION    = 58.0   # 영상 최대 길이 (초) — 60초 기준 2초 여유
PER_CUT_MAX     = 12.0   # 컷당 최대 길이 (초)
FADE_DURATION   = 0.5    # 크로스페이드 (초)
INTRO_FADE      = 0.5    # 첫 컷 페이드인 (초)
OUTRO_FADE      = 1.0    # 마지막 컷 페이드아웃 (초)
ZOOM_START      = 1.00   # Ken Burns 시작 배율
ZOOM_END        = 1.05   # Ken Burns 종료 배율
FINAL_W         = 1080
FINAL_H         = 1920
FPS             = 30


def calc_per_cut(cut_count: int) -> float:
    """컷 수에 따라 MAX_DURATION 안에 맞는 컷당 길이를 계산한다."""
    transition_total = FADE_DURATION * (cut_count - 1)
    per_cut = (MAX_DURATION - transition_total) / cut_count
    return min(per_cut, PER_CUT_MAX)


# ── Ken Burns 클립 생성 ───────────────────────────────────────────────────────

def make_ken_burns_clip(img_path: Path, duration: float = 10.0) -> VideoClip:
    """
    이미지를 1080×1920으로 리사이즈 후 Ken Burns 줌인 효과를 적용한
    VideoClip을 반환한다.

    동작 원리:
      - 이미지를 최종 크기의 (ZOOM_END × 1.01)배로 확대해 여백을 확보
      - 시간 t에 따라 crop 영역을 줄여 줌인 효과 구현
      - crop 후 FINAL_W × FINAL_H 로 resize
    """
    # 원본 이미지를 기본 크기로 미리 준비 (커버 + 여유분)
    src = PILImage.open(str(img_path)).convert("RGB")
    src_w, src_h = src.size
    cover_scale = max(FINAL_W / src_w, FINAL_H / src_h) * (ZOOM_END + 0.01)
    base_w = int(src_w * cover_scale)
    base_h = int(src_h * cover_scale)
    base_arr = np.array(src.resize((base_w, base_h), PILImage.LANCZOS))

    def make_frame(t: float) -> np.ndarray:
        # 시간에 따른 줌 배율 (선형 보간)
        zoom = ZOOM_START + (ZOOM_END - ZOOM_START) * (t / duration)

        # 이 배율에서 crop할 영역 크기
        crop_w = int(base_w / zoom)
        crop_h = int(base_h / zoom)

        # 중앙 기준 crop
        x0 = (base_w - crop_w) // 2
        y0 = (base_h - crop_h) // 2
        cropped = base_arr[y0 : y0 + crop_h, x0 : x0 + crop_w]

        # 최종 해상도로 resize
        frame = PILImage.fromarray(cropped).resize(
            (FINAL_W, FINAL_H), PILImage.LANCZOS
        )
        return np.array(frame)

    clip = VideoClip(make_frame, duration=duration)
    return clip.set_fps(FPS)


# ── 크로스페이드 연결 ─────────────────────────────────────────────────────────

def concat_with_crossfade(clips: list[VideoClip], fade: float = FADE_DURATION) -> VideoClip:
    """
    클립 목록을 크로스페이드로 연결한다.
    첫 번째 클립 제외 나머지에 crossfadein 적용 후 padding=-fade 로 concat.
    """
    faded = [clips[0]]
    for clip in clips[1:]:
        faded.append(clip.crossfadein(fade))
    return concatenate_videoclips(faded, padding=-fade, method="compose")


# ── 메인 ─────────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description="자막 이미지 → Ken Burns 영상")
    ap.add_argument("--prompts", default="meditation-shorts/results/prompts.json")
    ap.add_argument("--imgdir",  default="meditation-shorts/results/subtitled")
    ap.add_argument("--outdir",  default="meditation-shorts/results/final")
    args = ap.parse_args()

    import json
    img_dir  = Path(args.imgdir)
    out_dir  = Path(args.outdir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 컷 수: prompts.json 우선, 없으면 이미지 파일 수로 폴백
    prompts_path = Path(args.prompts)
    if prompts_path.exists():
        cut_count = len(json.loads(prompts_path.read_text(encoding="utf-8")))
    else:
        cut_count = len(list(img_dir.glob("scene_*.png")))

    img_paths = sorted(img_dir.glob("scene_*.png"))
    if not img_paths:
        raise SystemExit(f"[오류] 이미지 없음: {img_dir}/scene_*.png")

    # 컷당 길이 자동 계산
    per_cut   = calc_per_cut(cut_count)
    n         = len(img_paths)
    total_sec = n * per_cut - (n - 1) * FADE_DURATION

    out_name = f"meditation_{datetime.now().strftime('%Y%m%d')}.mp4"
    out_path = out_dir / out_name

    print(f"[05-video] {n}개 씬  /  1080x1920  /  {FPS}fps")
    print(f"           컷당 {per_cut:.1f}초  (MAX {MAX_DURATION}s 기준, 상한 {PER_CUT_MAX}s)")
    print(f"           Ken Burns {ZOOM_START}x->{ZOOM_END}x  /  크로스페이드 {FADE_DURATION}s")
    print(f"           페이드인 {INTRO_FADE}s  /  페이드아웃 {OUTRO_FADE}s")
    print(f"           예상 길이: {total_sec:.1f}초")
    print("-" * 55)

    clips = []
    for i, path in enumerate(img_paths, 1):
        print(f"  컷 {i}/{n}  Ken Burns 렌더링 중...  ({path.name})")
        clips.append(make_ken_burns_clip(path, per_cut))

    # 인트로 / 아웃트로 페이드
    clips[0]  = clips[0].fadein(INTRO_FADE)
    clips[-1] = clips[-1].fadeout(OUTRO_FADE)

    print("-" * 55)
    print("  크로스페이드 연결 + 인코딩 중...")

    final = concat_with_crossfade(clips, FADE_DURATION)

    final.write_videofile(
        str(out_path),
        fps=FPS,
        codec="libx264",
        preset="medium",
        ffmpeg_params=["-crf", "20", "-movflags", "+faststart"],
        logger=None,
    )

    actual_sec = final.duration
    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"\n[05-video] 완료")
    print(f"  파일  : {out_path}")
    print(f"  길이  : {actual_sec:.1f}초  /  컷당 {per_cut:.1f}초")
    print(f"  크기  : {size_mb:.1f} MB")


if __name__ == "__main__":
    main()
