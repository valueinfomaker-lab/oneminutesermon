"""
core/app.py
===========
Gradio 웹 UI — 설교 원고 입력 → 숏츠 영상 자동 생성

실행:
    pip install gradio
    python meditation-shorts/core/app.py
브라우저: http://localhost:7860
"""

import sys
import json
import importlib.util
from io import StringIO
from contextlib import redirect_stdout
from pathlib import Path
from datetime import datetime

# ── 경로 설정 (절대 경로 기준) ───────────────────────────────────────────────
CORE_DIR    = Path(__file__).parent.resolve()
BASE        = CORE_DIR.parent                          # meditation-shorts/
RESULTS     = BASE / "results"
INPUT_MD    = BASE / "input.md"
STYLE_GUIDE = BASE / "references" / "style-guide.md"
IMG_DIR     = RESULTS / "images"
SUB_DIR     = RESULTS / "subtitled"
FINAL_DIR   = RESULTS / "final"


# ── 스킬 모듈 동적 import ────────────────────────────────────────────────────
def _load(alias: str, rel_path: str):
    """BASE 기준 상대 경로의 .py 파일을 모듈로 로드한다."""
    full = BASE / rel_path
    spec = importlib.util.spec_from_file_location(alias, full)
    mod  = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


parse_skill      = _load("parse_skill",      "skills/01-parse/parse.py")
scene_planner    = _load("scene_planner",    "skills/02-scene/scene_planner.py")
imagegen         = _load("imagegen",         "skills/03-imagegen/imagegen.py")
subtitle_overlay = _load("subtitle_overlay", "skills/04-subtitle/subtitle_overlay.py")
video_composer   = _load("video_composer",   "skills/05-video/video_composer.py")

# ingest.py — core/ 디렉토리를 sys.path에 추가 후 import
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))
from ingest import parse_sermon, generate_script_template, write_input_md  # noqa: E402

try:
    import gradio as gr
except ImportError:
    raise SystemExit("[오류] gradio가 없습니다.\n       pip install gradio")

try:
    from PIL import Image as PILImage
except ImportError:
    raise SystemExit("[오류] Pillow가 없습니다.\n       pip install Pillow")


# ════════════════════════════════════════════════════════════════════════════
#  파이프라인 (generator — yield로 실시간 업데이트)
# ════════════════════════════════════════════════════════════════════════════

def run_pipeline(raw_text: str):
    """
    설교 원고 → 영상 전체 파이프라인.
    매 단계마다 (log_str, gallery_list, video_path) 튜플을 yield한다.
    에러 발생 시 로그에 기록하고 중단한다.
    """
    lines:   list[str] = []
    gallery: list[str] = []
    video:   str | None = None
    TOTAL = 6

    def log(msg: str) -> str:
        lines.append(msg)
        return "\n".join(lines)

    def ok(step: int, label: str, note: str = "") -> str:
        suffix = f"  ({note})" if note else ""
        return log(f"[{step}/{TOTAL}] {label} 완료{suffix}")

    def err(step: int, label: str, exc: Exception) -> str:
        return log(f"[{step}/{TOTAL}] [오류] {label}: {exc}")

    # ── 입력 검증 ─────────────────────────────────────────────────────────
    if not raw_text.strip():
        yield log("[오류] 설교 원고가 비어 있습니다."), gallery, video
        return

    # ── Step 1: 원고 파싱 + 스크립트 생성 + input.md ─────────────────────
    yield log(f"[1/{TOTAL}] 원고 파싱 + 스크립트 생성 중..."), gallery, video

    try:
        sermon = parse_sermon(raw_text)
        if not sermon["title"]:
            sermon["title"] = "말씀 묵상"
        script = generate_script_template(sermon)
        write_input_md(sermon, script, INPUT_MD)
        yield ok(1, "input.md 생성",
                 f"{sermon['title']} / {sermon['scripture_ref']} / "
                 f"포인트 {len(sermon['sermon_points'])}개"), gallery, video
    except Exception as e:
        yield err(1, "원고 파싱", e), gallery, video
        return

    # ── Step 2: scene_data.json ───────────────────────────────────────────
    yield log(f"[2/{TOTAL}] scene_data.json 생성 중..."), gallery, video

    try:
        scene_data_path = RESULTS / "scene_data.json"
        scene_data_path.parent.mkdir(parents=True, exist_ok=True)

        with redirect_stdout(StringIO()):
            data = parse_skill.parse(INPUT_MD)

        scene_data_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        yield ok(2, "scene_data.json",
                 f"{len(data['scenes'])}개 장면"), gallery, video
    except Exception as e:
        yield err(2, "scene_data.json", e), gallery, video
        return

    # ── Step 3: prompts.json ──────────────────────────────────────────────
    yield log(f"[3/{TOTAL}] prompts.json 생성 중..."), gallery, video

    try:
        prompts_path = RESULTS / "prompts.json"

        with redirect_stdout(StringIO()):
            styles  = scene_planner.load_style_guide(STYLE_GUIDE)
            prompts = scene_planner.plan(data, styles)

        prompts_path.write_text(
            json.dumps(prompts, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        yield ok(3, "prompts.json",
                 f"{len(prompts)}개 프롬프트"), gallery, video
    except Exception as e:
        yield err(3, "prompts.json", e), gallery, video
        return

    # ── Step 4: 이미지 생성 ────────────────────────────────────────────────
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    yield log(f"[4/{TOTAL}] 이미지 생성 중... (씬당 약 10~30초)"), gallery, video

    img_success = 0
    for item in prompts:
        n     = item["scene_number"]
        label = item["label"]
        out_p = IMG_DIR / f"scene_{n:02d}.png"

        yield log(f"  컷 {n}/{len(prompts)} [{label}] 요청 중..."), gallery, video

        try:
            img_bytes = imagegen.generate_image(
                item["image_prompt_en"], item["negative_prompt_en"]
            )
            out_p.write_bytes(img_bytes)
            yield log(f"  컷 {n} 완료  ({len(img_bytes) // 1024} KB)"), gallery, video
            img_success += 1
        except Exception as e:
            yield log(f"  컷 {n} [실패] {e}"), gallery, video

    yield ok(4, "이미지 생성",
             f"성공 {img_success}/{len(prompts)}"), gallery, video

    if img_success == 0:
        yield log("[중단] 생성된 이미지가 없습니다."), gallery, video
        return

    # ── Step 5: 자막 오버레이 ──────────────────────────────────────────────
    SUB_DIR.mkdir(parents=True, exist_ok=True)
    yield log(f"[5/{TOTAL}] 자막 오버레이 중..."), gallery, video

    try:
        sample = IMG_DIR / "scene_01.png"
        sample_w = PILImage.open(sample).width if sample.exists() else 576
        font_size = max(16, int(sample_w * 0.045))

        with redirect_stdout(StringIO()):
            font = subtitle_overlay.find_korean_font(font_size)

        sub_success = 0
        for item in prompts:
            with redirect_stdout(StringIO()):
                ok_flag = subtitle_overlay.process_scene(
                    scene_num=item["scene_number"],
                    narration=item["narration"],
                    img_dir=IMG_DIR,
                    out_dir=SUB_DIR,
                    font=font,
                    total=len(prompts),
                )
            if ok_flag:
                sub_success += 1

        # 갤러리 업데이트 (자막 포함 이미지)
        gallery = sorted(str(p) for p in SUB_DIR.glob("scene_*.png"))

        yield ok(5, "자막 오버레이",
                 f"{sub_success}/{len(prompts)}개"), gallery, video
    except Exception as e:
        yield err(5, "자막 오버레이", e), gallery, video
        return

    # ── Step 6: 영상 합성 (Ken Burns + 크로스페이드) ───────────────────────
    FINAL_DIR.mkdir(parents=True, exist_ok=True)
    yield log(f"[6/{TOTAL}] 영상 합성 중... (약 1~3분 소요)"), gallery, video

    try:
        img_paths = sorted(SUB_DIR.glob("scene_*.png"))
        per_cut   = video_composer.calc_per_cut(len(prompts))

        clips = []
        for i, path in enumerate(img_paths, 1):
            yield log(f"  컷 {i}/{len(img_paths)} Ken Burns 렌더링..."), gallery, video
            clips.append(video_composer.make_ken_burns_clip(path, per_cut))

        clips[0]  = clips[0].fadein(video_composer.INTRO_FADE)
        clips[-1] = clips[-1].fadeout(video_composer.OUTRO_FADE)

        final_clip = video_composer.concat_with_crossfade(
            clips, video_composer.FADE_DURATION
        )

        out_name = f"meditation_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4"
        out_path = FINAL_DIR / out_name

        yield log("  인코딩 중... (libx264 / crf 20)"), gallery, video

        with redirect_stdout(StringIO()):
            final_clip.write_videofile(
                str(out_path),
                fps=video_composer.FPS,
                codec="libx264",
                preset="medium",
                ffmpeg_params=["-crf", "20", "-movflags", "+faststart"],
                logger=None,
            )

        size_mb = out_path.stat().st_size / (1024 * 1024)
        video = str(out_path)

        yield ok(6, "영상 합성",
                 f"{final_clip.duration:.1f}s / {size_mb:.1f} MB"), gallery, video

    except Exception as e:
        yield err(6, "영상 합성", e), gallery, video
        return

    yield log("\n=== 모든 단계 완료 ==="), gallery, video


# ════════════════════════════════════════════════════════════════════════════
#  Gradio UI
# ════════════════════════════════════════════════════════════════════════════

PLACEHOLDER = """\
● 새벽예배말씀 (4/6)
● 본문 말씀: 사무엘상 7:5~12
● 설교 노트: 에벤에셀의 하나님 (서광석 목사님)
우리는 삶 속에서 수많은 위기를 경험하지만, 하나님께서는 지금까지도 그리고 앞으로도 우리를 도우시는 분이십니다.
1. 우상을 버리고 하나님께로 돌아가는 삶
2. 회개와 돌이킴의 중요성
3. 기도의 자리로 나아가는 공동체
4. 하나님께 맡길 때 이루어지는 승리
우상을 버리고 하나님께로 돌이켜 기도의 자리로 나아갈 때, 에벤에셀의 하나님께서 동일하게 도우시는 은혜를 경험하게 됩니다.\
"""

CSS = """
#run-btn { font-size: 1.1em; }
#log-box textarea { font-family: monospace; font-size: 0.85em; }
"""

with gr.Blocks(title="1분 말씀 묵상 숏츠 생성기", theme=gr.themes.Soft(), css=CSS) as demo:

    gr.Markdown("## 1분 말씀 묵상 숏츠 생성기")
    gr.Markdown("설교 원고를 붙여넣고 **영상 생성** 버튼을 누르세요. "
                "이미지 생성 포함 전체 약 3~5분 소요됩니다.")

    with gr.Row():
        with gr.Column(scale=5):
            sermon_input = gr.Textbox(
                label="설교 원고",
                placeholder=PLACEHOLDER,
                lines=20,
                max_lines=50,
            )
        with gr.Column(scale=5):
            log_output = gr.Textbox(
                label="진행 로그",
                lines=20,
                max_lines=50,
                interactive=False,
                elem_id="log-box",
            )

    run_btn = gr.Button("영상 생성", variant="primary", size="lg", elem_id="run-btn")

    gallery_output = gr.Gallery(
        label="씬 이미지 (자막 포함)",
        columns=4,
        height=320,
        object_fit="contain",
    )

    video_output = gr.Video(label="완성 영상", height=480)

    run_btn.click(
        fn=run_pipeline,
        inputs=[sermon_input],
        outputs=[log_output, gallery_output, video_output],
    )

if __name__ == "__main__":
    demo.queue().launch(
        server_name="0.0.0.0",
        server_port=7860,
        share=False,
        inbrowser=True,
    )
