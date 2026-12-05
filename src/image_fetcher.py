"""
이미지 가져오기 및 프리미엄 한글 매거진 카드뉴스 썸네일 합성 모듈
우선순위: Imagen → Pexels → Pixabay → Picsum(항상 성공) + Pillow 고해상도 한글 타이포그래피 합성
"""

import os
import re
import io
import requests
import random
import hashlib
from datetime import datetime
from PIL import Image, ImageDraw, ImageFont, ImageEnhance


QUERIES = {
    "금융": ["finance banking", "financial planning desk", "modern investment office", "calculator savings"],
    "의학/건강": ["healthcare wellness", "medical doctor consultation", "healthy nutrition lifestyle", "hospital checkup"],
    "생활정보": ["modern home family", "smart lifestyle document", "city architecture korea", "happy family planning"],
}

EXCLUDED = ["surgery", "blood", "injection", "needle", "operation"]


def _strip_emojis(text: str) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"[^\w\s가-힣ㄱ-ㅎㅏ-ㅣ0-9·.,!?%~+\-()/\[\]:|&]", "", str(text))
    return re.sub(r"\s+", " ", cleaned).strip()


def _find_korean_font(bold: bool = True) -> str | None:
    """Windows 로컬 및 Ubuntu(GitHub Actions fonts-nanum) 한글 폰트 자동 탐색"""
    candidates = [
        "C:/Windows/Fonts/malgunbd.ttf",
        "C:/Windows/Fonts/NanumGothicExtraBold.ttf",
        "C:/Windows/Fonts/NanumGothicBold.ttf",
        "/usr/share/fonts/truetype/nanum/NanumGothicExtraBold.ttf",
        "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
        "/usr/share/fonts/truetype/nanum/NanumSquareB.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "C:/Windows/Fonts/malgun.ttf",
        "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    ]
    if not bold:
        candidates = [
            "C:/Windows/Fonts/malgunbd.ttf",
            "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
            "C:/Windows/Fonts/malgun.ttf",
            "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
        ] + candidates
    for p in candidates:
        if os.path.exists(p):
            return p
    return None


class ImageFetcher:
    def __init__(self, site: str = "life"):
        self.site = site
        self.pexels_key = os.getenv("PEXELS_API_KEY")
        self.pixabay_key = os.getenv("PIXABAY_API_KEY", "")
        self.gemini_key = os.getenv("GEMINI_API_KEY")
        self.client = None
        if self.gemini_key:
            try:
                from google import genai
                self.client = genai.Client(api_key=self.gemini_key)
            except Exception as e:
                print(f"  [경고] Google GenAI SDK 로드 실패: {e}")

    def _fit_font(self, font_path: str | None, text: str, max_width: int, start_size: int, min_size: int = 26):
        if not font_path:
            return ImageFont.load_default()
        size = start_size
        dummy = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        while size >= min_size:
            font = ImageFont.truetype(font_path, size)
            bbox = dummy.textbbox((0, 0), text, font=font)
            if (bbox[2] - bbox[0]) <= max_width:
                return font
            size -= 3
        return ImageFont.truetype(font_path, min_size)

    def _center_crop(self, img: Image.Image, target_w: int, target_h: int) -> Image.Image:
        img = img.convert("RGB")
        src_w, src_h = img.size
        target_ratio = target_w / target_h
        src_ratio = src_w / src_h
        if src_ratio > target_ratio:
            new_w = int(src_h * target_ratio)
            left = (src_w - new_w) // 2
            img = img.crop((left, 0, left + new_w, src_h))
        else:
            new_h = int(src_w / target_ratio)
            top = (src_h - new_h) // 2
            img = img.crop((0, top, src_w, top + new_h))
        return img.resize((target_w, target_h), Image.Resampling.LANCZOS)

    def _get_theme(self, category: str, title: str) -> dict:
        if "의학" in category or "건강" in category or re.search(r"증상|치료|병원|검진|접종|질환|실손", title):
            return {
                "accent": (16, 185, 129),       # 에메랄드
                "highlight": (167, 243, 208),   # 민트 골드
                "badge_bg": (5, 150, 105),
                "panel": (6, 24, 20),
                "default_badge": "전문의학·건강브리핑",
            }
        if re.search(r"세금|절세|연말정산|공제|양도|증여|환급", title):
            return {
                "accent": (245, 158, 11),       # 앰버 골드
                "highlight": (253, 224, 71),    # 브라이트 골드
                "badge_bg": (217, 119, 6),
                "panel": (17, 15, 10),
                "default_badge": "세금·절세 핵심전략",
            }
        if re.search(r"지원금|장려금|바우처|수당|급여|기초연금|내일배움", title):
            return {
                "accent": (59, 130, 246),       # 로얄 블루
                "highlight": (253, 224, 71),    # 옐로우 골드
                "badge_bg": (37, 99, 235),
                "panel": (9, 16, 32),
                "default_badge": "정부지원금 필수체크",
            }
        return {
            "accent": (37, 99, 235),
            "highlight": (254, 240, 138),
            "badge_bg": (29, 78, 216),
            "panel": (10, 15, 28),
            "default_badge": "금융·자산 핵심가이드",
        }

    def compose_featured_card(self, raw_bytes: bytes, out_path: str, category: str, keyword_ko: str, article_meta: dict | None) -> bool:
        """1280x720 고클릭(High-CTR) 한글 매거진 대표 썸네일 합성"""
        try:
            meta = article_meta or {}
            title_full = _strip_emojis(meta.get("title") or keyword_ko)
            theme = self._get_theme(category, title_full)

            badge_text = _strip_emojis(meta.get("thumb_badge")) or theme["default_badge"]
            line1 = _strip_emojis(meta.get("thumb_line1")) or _strip_emojis(keyword_ko)[:11]
            line2 = _strip_emojis(meta.get("thumb_line2")) or "핵심 기준 총정리"
            sub_text = _strip_emojis(meta.get("thumb_sub")) or title_full[:26]
            brand_label = "WINONE WORKER" if self.site == "worker" else "WINONE LIFE"

            base = Image.open(io.BytesIO(raw_bytes))
            base = self._center_crop(base, 1280, 720)
            base = ImageEnhance.Color(base).enhance(1.12)
            base = ImageEnhance.Contrast(base).enhance(1.06)

            # 상단 사진 시인성 유지 + 하단 진한 매거진 그라데이션 오버레이
            overlay = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
            ov_draw = ImageDraw.Draw(overlay)
            pr, pg, pb = theme["panel"]
            for y in range(720):
                ratio = y / 719.0
                if ratio < 0.42:
                    alpha = int(45 + ratio * 95)
                elif ratio < 0.60:
                    alpha = int(85 + ((ratio - 0.42) / 0.18) * 135)
                else:
                    alpha = int(220 + ((ratio - 0.60) / 0.40) * 28)
                ov_draw.line([(0, y), (1280, y)], fill=(pr, pg, pb, min(alpha, 248)))

            # 외곽 액센트 프레임
            ov_draw.rounded_rectangle([22, 22, 1258, 698], radius=20, outline=(*theme["accent"], 235), width=5)
            ov_draw.rounded_rectangle([34, 34, 1246, 686], radius=15, outline=(255, 255, 255, 75), width=2)

            # 중앙 구분선 액센트 바
            ov_draw.rounded_rectangle([90, 355, 1190, 360], radius=2, fill=(*theme["accent"], 225))

            font_bold = _find_korean_font(bold=True)
            f_badge = self._fit_font(font_bold, badge_text, 270, 26, 20)
            f_brand = self._fit_font(font_bold, brand_label, 210, 20, 16)
            f_line1 = self._fit_font(font_bold, line1, 1080, 68, 42)
            f_line2 = self._fit_font(font_bold, line2, 1080, 76, 46)
            f_sub = self._fit_font(font_bold, sub_text, 900, 27, 20)

            # 좌상단 카테고리 캡슐 배지 (순수 벡터 원형 포인트)
            badge_bbox = ov_draw.textbbox((0, 0), badge_text, font=f_badge)
            badge_w = max(230, (badge_bbox[2] - badge_bbox[0]) + 74)
            ov_draw.rounded_rectangle([62, 54, 62 + badge_w, 110], radius=28, fill=(*theme["badge_bg"], 245), outline=(255, 255, 255, 210), width=2)
            ov_draw.ellipse([84, 73, 102, 91], fill=(254, 240, 138, 255))
            ov_draw.text((114, 82), badge_text, font=f_badge, fill=(255, 255, 255, 255), anchor="lm")

            # 우상단 브랜드 캡슐
            ov_draw.rounded_rectangle([1000, 56, 1218, 102], radius=23, fill=(15, 23, 42, 205), outline=(148, 163, 184, 140), width=1)
            ov_draw.text((1109, 79), brand_label, font=f_brand, fill=(241, 245, 249, 245), anchor="mm")

            # 메인 1줄차 (화이트 + 블랙 스트로크)
            ov_draw.text(
                (640, 425),
                line1,
                font=f_line1,
                fill=(255, 255, 255, 255),
                anchor="mm",
                stroke_width=8,
                stroke_fill=(0, 0, 0, 245),
            )

            # 메인 2줄차 (하이라이트 골드/민트 + 블랙 스트로크)
            ov_draw.text(
                (640, 525),
                line2,
                font=f_line2,
                fill=(*theme["highlight"], 255),
                anchor="mm",
                stroke_width=9,
                stroke_fill=(0, 0, 0, 250),
            )

            # 하단 서브타이틀 바
            ov_draw.rounded_rectangle([150, 596, 1130, 656], radius=15, fill=(15, 23, 42, 238), outline=(*theme["accent"], 220), width=3)
            ov_draw.text((640, 626), sub_text, font=f_sub, fill=(248, 250, 252, 255), anchor="mm")

            composed = Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")
            os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
            composed.save(out_path, format="JPEG", quality=91, optimize=True)
            return True
        except Exception as e:
            print(f"  [썸네일 합성 오류] 원본 이미지 폴백 사용: {e}")
            return False

    def compose_body_card(self, raw_bytes: bytes, out_path: str, category: str, keyword_ko: str, article_meta: dict | None) -> bool:
        """1200x675 본문 중간 핵심 요약 배너형 이미지 합성"""
        try:
            meta = article_meta or {}
            summary_line = _strip_emojis(meta.get("body_card_summary")) or f"{_strip_emojis(keyword_ko)} 핵심 체크포인트"
            theme = self._get_theme(category, summary_line)

            base = Image.open(io.BytesIO(raw_bytes))
            base = self._center_crop(base, 1200, 675)

            overlay = Image.new("RGBA", (1200, 675), (0, 0, 0, 0))
            ov_draw = ImageDraw.Draw(overlay)
            # 하단 바 영역만 깔끔한 반투명 다크 리본 적용
            ov_draw.rounded_rectangle([32, 558, 1168, 646], radius=16, fill=(15, 23, 42, 228), outline=(*theme["accent"], 215), width=2)
            ov_draw.rounded_rectangle([48, 574, 58, 630], radius=4, fill=(*theme["highlight"], 255))

            font_bold = _find_korean_font(bold=True)
            f_text = self._fit_font(font_bold, f"핵심 체크 | {summary_line}", 1060, 28, 20)
            ov_draw.text((76, 602), f"핵심 체크  |  {summary_line}", font=f_text, fill=(255, 255, 255, 255), anchor="lm")

            composed = Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")
            os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
            composed.save(out_path, format="JPEG", quality=89, optimize=True)
            return True
        except Exception as e:
            print(f"  [본문 카드 합성 오류] 원본 폴백: {e}")
            return False

    def _pexels_multi(self, query: str, category: str, count: int = 3) -> list:
        if not self.pexels_key:
            return []
        search_query = query or random.choice(QUERIES.get(category, ["lifestyle"]))
        try:
            resp = requests.get(
                "https://api.pexels.com/v1/search",
                headers={"Authorization": self.pexels_key},
                params={"query": search_query, "per_page": 20, "orientation": "landscape", "size": "large"},
                timeout=15
            )
            if resp.status_code == 200:
                photos = resp.json().get("photos", [])
                photos = [p for p in photos if not any(kw in p.get("alt", "").lower() for kw in EXCLUDED)]
                if len(photos) < count:
                    # 너무 좁은 영어 검색어일 경우 카테고리 대표 쿼리로 재검색 보충
                    fallback_q = random.choice(QUERIES.get(category, ["finance lifestyle"]))
                    r2 = requests.get(
                        "https://api.pexels.com/v1/search",
                        headers={"Authorization": self.pexels_key},
                        params={"query": fallback_q, "per_page": 15, "orientation": "landscape", "size": "large"},
                        timeout=12
                    )
                    if r2.status_code == 200:
                        photos.extend(r2.json().get("photos", []))

                selected = random.sample(photos, count) if len(photos) >= count else photos
                return [
                    {
                        "medium_url": p["src"]["large"],
                        "url": p["src"]["large"],
                        "photographer": p.get("photographer", "Pexels"),
                        "alt": p.get("alt", search_query),
                        "source": "Pexels"
                    }
                    for p in selected
                ]
        except Exception as e:
            print(f"  Pexels 연결 오류: {e}")
        return []

    def _picsum_multi(self, keyword: str, count: int = 3) -> list:
        results = []
        base_seed = int(hashlib.md5(keyword.encode()).hexdigest(), 16) % 1000
        for i in range(count):
            seed = (base_seed + i * 137) % 1000
            url = f"https://picsum.photos/seed/{seed}/1280/720"
            results.append({
                "medium_url": url,
                "url": url,
                "photographer": f"Editorial Archive {i+1}",
                "alt": f"{keyword} 관련 이미지 {i+1}",
                "source": "Editorial"
            })
        return results

    def _fetch_raw_bytes(self, img_item: dict) -> bytes | None:
        if img_item.get("local_path") and os.path.exists(img_item["local_path"]):
            with open(img_item["local_path"], "rb") as f:
                return f.read()
        url = img_item.get("url") or img_item.get("medium_url")
        if not url:
            return None
        try:
            r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code == 200 and len(r.content) > 1500:
                return r.content
        except Exception:
            pass
        return None

    def get_image(self, keyword_en: str, category: str = None, keyword_ko: str = "") -> dict:
        return self.get_images(keyword_en, category, keyword_ko, count=1)[0]

    def get_images(self, keyword_en: str, category: str = None, keyword_ko: str = "", count: int = 3, article_meta: dict = None) -> list:
        """베이스 이미지 확보 후 1번(대표 썸네일 1280x720 한글 매거진 카드), 2번(본문 요약 카드)로 프리미엄 합성"""
        category = category or "생활정보"
        query = keyword_en.strip() if keyword_en else ""
        keyword_display = keyword_ko.strip() if keyword_ko else query

        raw_candidates = []

        # 1순위: Imagen
        if self.client:
            prompt = (
                f"A high-quality, professional, clean editorial photography representing '{query}' in the theme of '{category}'. "
                f"Modern Korean lifestyle/financial magazine aesthetic, 16:9 aspect ratio, no text, no watermark."
            )
            try:
                result = self.client.models.generate_images(
                    model='imagen-4.0-generate-001',
                    prompt=prompt,
                    config=dict(number_of_images=count, aspect_ratio='16:9', output_mime_type='image/png')
                )
                if result.generated_images and len(result.generated_images) >= count:
                    os.makedirs("images", exist_ok=True)
                    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                    for i, gen_img in enumerate(result.generated_images):
                        p = f"images/raw_gen_{ts}_{i+1}.png"
                        with open(p, "wb") as f:
                            f.write(gen_img.image.image_bytes)
                        raw_candidates.append({
                            "local_path": p,
                            "photographer": "WinOne Editorial",
                            "alt": f"{keyword_display} 관련 이미지 {i+1}",
                            "source": "Editorial AI"
                        })
            except Exception as e:
                print(f"  Imagen 스킵 → 고화질 스톡 사진 + 한글 매거진 카드 합성 진행 ({str(e)[:50]})")

        # 2순위: Pexels HD
        if len(raw_candidates) < count and self.pexels_key:
            raw_candidates.extend(self._pexels_multi(query, category, count - len(raw_candidates)))

        # 3순위: Picsum 보충
        if len(raw_candidates) < count:
            raw_candidates.extend(self._picsum_multi(query or category, count - len(raw_candidates)))

        raw_candidates = raw_candidates[:count]

        # 한글 매거진 카드 합성 적용 (1번: 대표 썸네일 카드, 2번: 본문 핵심체크 배너 카드)
        img_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "images")
        os.makedirs(img_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        for idx, item in enumerate(raw_candidates):
            img_bytes = self._fetch_raw_bytes(item)
            if not img_bytes:
                continue
            if idx == 0:
                card_path = os.path.join(img_dir, f"featured_card_{ts}.jpg")
                if self.compose_featured_card(img_bytes, card_path, category, keyword_display, article_meta):
                    item["local_path"] = card_path
                    print(f"  ✓ [대표 썸네일] 한글 매거진 하이-CTR 카드 합성 완료: {card_path}")
            elif idx == 1:
                body_path = os.path.join(img_dir, f"body_card_{ts}.jpg")
                if self.compose_body_card(img_bytes, body_path, category, keyword_display, article_meta):
                    item["local_path"] = body_path
                    print(f"  ✓ [본문 카드] 핵심 체크포인트 배너 이미지 합성 완료: {body_path}")

        return raw_candidates

    def download_image(self, image_data: dict, save_path: str) -> bool:
        url = image_data.get("medium_url") or image_data.get("url")
        if not url:
            return False
        try:
            resp = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code == 200 and len(resp.content) > 1000:
                with open(save_path, "wb") as f:
                    f.write(resp.content)
                return True
        except Exception as e:
            print(f"  이미지 다운로드 오류: {e}")
        return False
