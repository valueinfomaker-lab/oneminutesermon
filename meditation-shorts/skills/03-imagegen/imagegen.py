"""
skills/03-imagegen/imagegen.py
================================
prompts.json의 각 씬 프롬프트로 이미지를 생성한다.

[ 현재 활성 ] Pollinations AI  — 인증 불필요, 무료
[ 주석 보존 ] Stability AI Core — 크레딧 필요, 나중에 복원 예정

사용법:
    python skills/03-imagegen/imagegen.py \
        --input  meditation-shorts/results/prompts.json \
        --outdir meditation-shorts/results/images

의존 패키지:
    pip install requests python-dotenv
"""

import json
import argparse
import traceback
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
import os

try:
    import requests
except ImportError:
    raise SystemExit("[오류] requests 패키지가 없습니다.\n       pip install requests")

try:
    from dotenv import load_dotenv
except ImportError:
    raise SystemExit("[오류] python-dotenv 패키지가 없습니다.\n       pip install python-dotenv")


# ════════════════════════════════════════════════════════════════
#  [활성] Pollinations AI 설정
# ════════════════════════════════════════════════════════════════

POLLINATIONS_BASE = "https://image.pollinations.ai/prompt/{prompt}"
IMG_WIDTH  = 576
IMG_HEIGHT = 1024   # 576×1024 ≈ 9:16


def generate_image(prompt: str, negative_prompt: str, **_) -> bytes:
    """
    Pollinations AI GET 요청 → PNG bytes 반환.
    negative_prompt는 현재 Pollinations가 공식 지원하지 않아 무시됨.
    """
    encoded = quote(prompt, safe="")
    url = (
        POLLINATIONS_BASE.format(prompt=encoded)
        + f"?width={IMG_WIDTH}&height={IMG_HEIGHT}&nologo=true"
    )
    response = requests.get(url, timeout=120)

    if response.status_code == 200:
        return response.content

    try:
        detail = response.json()
    except Exception:
        detail = response.text[:300]
    raise RuntimeError(f"HTTP {response.status_code} / {detail}")


def load_api_key(env_path: str | None = None) -> None:
    """Pollinations는 API 키 불필요 — 호환성을 위해 유지."""
    pass


# ════════════════════════════════════════════════════════════════
#  [보존] Stability AI Core 설정 — 나중에 되돌릴 때 아래 블록 활성화
# ════════════════════════════════════════════════════════════════

# STABILITY_ENDPOINT = "https://api.stability.ai/v2beta/stable-image/generate/core"
# STABILITY_ASPECT   = "9:16"
# STABILITY_FORMAT   = "png"
#
# def load_api_key(env_path: str | None = None) -> str:
#     load_dotenv(env_path)
#     key = os.getenv("STABILITY_API_KEY", "").strip()
#     if not key:
#         raise SystemExit(
#             "[오류] .env 파일에 STABILITY_API_KEY가 없습니다.\n"
#             "       STABILITY_API_KEY=sk-... 형식으로 추가하세요.\n"
#             "       API 키 발급: https://platform.stability.ai/account/keys"
#         )
#     return key
#
# def generate_image(prompt: str, negative_prompt: str, api_key: str = "") -> bytes:
#     """Stability AI Core API 호출 → PNG bytes 반환."""
#     response = requests.post(
#         STABILITY_ENDPOINT,
#         headers={
#             "Authorization": f"Bearer {api_key}",
#             "Accept": "image/*",
#         },
#         files={"none": ""},
#         data={
#             "prompt":          prompt,
#             "negative_prompt": negative_prompt,
#             "aspect_ratio":    STABILITY_ASPECT,
#             "output_format":   STABILITY_FORMAT,
#         },
#         timeout=120,
#     )
#     if response.status_code == 200:
#         return response.content
#     try:
#         detail = response.json()
#     except Exception:
#         detail = response.text[:300]
#     raise RuntimeError(f"HTTP {response.status_code} / {detail}")


# ════════════════════════════════════════════════════════════════
#  공통 — 에러 로그 / 메인
# ════════════════════════════════════════════════════════════════

def log_error(log_path: Path, scene_number: int, label: str, error: Exception) -> None:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = (
        f"[{timestamp}] 씬 {scene_number} [{label}] 실패\n"
        f"  {type(error).__name__}: {error}\n"
        f"  {traceback.format_exc().strip()}\n"
        + "-" * 60 + "\n"
    )
    with log_path.open("a", encoding="utf-8") as f:
        f.write(entry)
    print(f"  [오류 기록] {log_path}")


def main():
    ap = argparse.ArgumentParser(description="prompts.json -> images/")
    ap.add_argument("--input",  default="meditation-shorts/results/prompts.json")
    ap.add_argument("--outdir", default="meditation-shorts/results/images")
    ap.add_argument("--env",    default="meditation-shorts/.env")
    args = ap.parse_args()

    prompts_path = Path(args.input)
    out_dir      = Path(args.outdir)
    log_path     = out_dir.parent / "errors.log"

    if not prompts_path.exists():
        raise SystemExit(f"[오류] 입력 파일 없음: {prompts_path}")

    out_dir.mkdir(parents=True, exist_ok=True)

    load_api_key(args.env)   # Pollinations는 no-op, Stability 복원 시 api_key 반환값 사용
    prompts: list[dict] = json.loads(prompts_path.read_text(encoding="utf-8"))
    total = len(prompts)

    print(f"[03-imagegen] Pollinations AI  /  {total}개 씬  /  출력: {out_dir}")
    print("=" * 60)

    success, fail = 0, 0

    for item in prompts:
        n        = item["scene_number"]
        label    = item["label"]
        theme    = item["style_theme"]
        prompt   = item["image_prompt_en"]
        neg      = item["negative_prompt_en"]
        out_path = out_dir / f"scene_{n:02d}.png"

        print(f"\n  컷 {n}/{total}  [{label}]  테마: {theme}")
        print(f"  프롬프트: {prompt[:72]}...")

        try:
            image_bytes = generate_image(prompt, neg)
            out_path.write_bytes(image_bytes)
            size_kb = len(image_bytes) // 1024
            print(f"  완료 - {out_path.name}  ({size_kb} KB)")
            success += 1

        except Exception as e:
            print(f"  [실패] {type(e).__name__}: {e}")
            log_error(log_path, n, label, e)
            fail += 1

    print(f"\n{'=' * 60}")
    print(f"[03-imagegen] 완료  성공: {success}  실패: {fail}  총: {total}")
    if fail:
        print(f"  오류 상세: {log_path}")
    print("=" * 60)


if __name__ == "__main__":
    main()


# =============================================================================
# Stability AI 복원 방법:
#   1. 위 [활성] Pollinations 블록의 generate_image / load_api_key 함수를 주석 처리
#   2. [보존] Stability AI 블록의 주석(#) 제거
#   3. main() 안의 load_api_key(args.env) 반환값을 api_key 변수에 받아
#      generate_image(prompt, neg, api_key=api_key) 로 변경
# =============================================================================
