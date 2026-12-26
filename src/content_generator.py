"""
콘텐츠 생성 모듈 - 비용 최적화 버전
- 3단계 생성 (아웃라인 → 본문+인간화 통합 → 메타)
- 아웃라인/키워드: claude-haiku (저렴)
- 본문: claude-sonnet (고품질)
- Pass 3 인간화 단계 제거 → 본문 생성 시 통합 처리
"""

import os
from google import genai
from google.genai import types
import json
import re
import requests
import base64


DISCLAIMER = {
    "금융": """
<div style="background:#f8f9fa;border-left:4px solid #007bff;padding:15px;margin:20px 0;border-radius:4px;">
<strong>⚠️ 투자/금융 면책조항</strong><br>
본 글은 일반적인 정보 제공을 목적으로 하며, 개인 금융 상담이나 투자 권유가 아닙니다. 금융 상품 가입 전 반드시 전문가 상담을 받으시기 바랍니다. 투자에는 원금 손실 위험이 있습니다.
</div>""",
    "의학/건강": """
<div style="background:#f8f9fa;border-left:4px solid #28a745;padding:15px;margin:20px 0;border-radius:4px;">
<strong>⚠️ 의학 정보 면책조항</strong><br>
본 글은 일반적인 건강 정보 제공을 목적으로 하며, 의학적 진단이나 치료를 대체하지 않습니다. 건강 관련 문제는 반드시 의사나 전문 의료진과 상담하시기 바랍니다.
</div>""",
    "생활정보": """
<div style="background:#f8f9fa;border-left:4px solid #ffc107;padding:15px;margin:20px 0;border-radius:4px;">
<strong>⚠️ 안내사항</strong><br>
본 글의 정보는 작성 시점 기준이며, 정부 정책이나 법령 변경에 따라 달라질 수 있습니다. 중요한 결정 전 반드시 공식 기관에서 확인하시기 바랍니다.
</div>"""
}


class ContentGenerator:
    CURRENT_YEAR = "2026"

    # 본문 생성 system prompt의 정적 부분 — 매 호출마다 동일하므로 prompt cache 대상
    _BODY_SYSTEM_STATIC = """직접 겪은 경험담을 바탕으로 SEO 최적화된 블로그 글을 씁니다.

【글쓰기 규칙】
1. 도입부: 매 글마다 동일한 문장 패턴("제가 작년에..." 반복) 대신 ①실제 민원·상담 사례 ②통계/정책 변화 대비 ③비용·기한 손해 체크 중 상황에 맞는 자연스러운 도입부로 시작
2. 본문: 흔한 오해·시행착오 사례 1개 이상 포함, 구체적 금액·비율·기한·기관명 명시
3. 문체: 친근하면서도 신뢰감 있는 설명체 (해요체/습니다체 일관 유지), 짧은 문장+긴 문장 교차
4. 금지: "물론", "또한", "따라서", "이처럼", "결론적으로", "요약하자면", "~에 대해 알아보겠습니다" 사용 금지
5. HTML 구조 엄수, 마크다운 절대 금지

【SEO/GEO 필수 규칙】
- H2 2개 이상에 포커스 키워드 포함
- 첫 문단 10% 이내 키워드 자연 배치
- 키워드 밀도 1.5~2.5% (15~20회)
- <strong> 태그로 키워드 강조 3회 이상
- 외부 링크: 제공된 외부 링크 목록의 URL과 앵커 텍스트를 활용하여 2개 이상 본문에 자연스럽게 DoFollow 링크로 삽입하십시오. 링크는 정보의 근거를 보강하는 인라인 인용 형태로 구성하십시오. (예: 국세청의 <a href="https://www.nts.go.kr" target="_blank" rel="noopener">양도세 세율 안내</a>에 따르면...)
- 내부 링크: 가짜 내부 링크(예: /관련글/)는 웹사이트 크롤링 에러(404)를 유발하여 SEO 감점 요인이 되므로 절대 본문에 직접 작성하지 마십시오. (하단에 관련 글 섹션이 시스템에서 자동 추가됩니다.)
- 총 분량: 1500~2000자

【정보 신뢰도 & GEO(Generative Engine Optimization) 규칙】
1. Direct Answer (피처드 스니펫 최적화): 도입부 극초반(첫 번째 H2 이전)에 검색 키워드에 대한 결론이나 정답을 2-3줄 내외로 일목요연하게 정리한 요점 요약 박스(<div style="background:#f1f3f4;border-left:4px solid #1a73e8;padding:12px 15px;margin:15px 0;border-radius:4px;"><strong>💡 핵심 요약</strong><br>내용</div>)를 작성하십시오.
2. 구체적 통계 및 데이터 강조: 본문에 관련 조사결과, 퍼센트(%), 금액 등 구체적인 데이터 수치를 명시하고 이를 표(Table)나 강조 텍스트로 시각화하십시오.

【스타일】
중요 내용: <span style="color:#1a73e8;font-weight:bold;">내용</span>
주의사항: <span style="color:#dc3545;font-weight:bold;">내용</span>
핵심박스: <div style="background:#fff3cd;border-left:4px solid #ffc107;padding:12px 15px;margin:15px 0;border-radius:4px;"><strong>💡 핵심 포인트</strong><br>내용</div>
주의박스: <div style="background:#f8d7da;border-left:4px solid #dc3545;padding:12px 15px;margin:15px 0;border-radius:4px;"><strong>⚠️ 주의</strong><br>내용</div>
꿀팁박스: <div style="background:#d4edda;border-left:4px solid #28a745;padding:12px 15px;margin:15px 0;border-radius:4px;"><strong>✅ 꿀팁</strong><br>내용</div>

【이미지 삽입】
본문 흐름에 맞추어 3개의 이미지를 아래 지정된 위치에 각각 정확히 삽입하십시오. (user 메시지에서 전달된 이미지 HTML 템플릿의 src 플레이스홀더를 그대로 사용하십시오)
- 첫 번째 이미지 (FEATURED_IMAGE): 첫 번째 H2 바로 아래에 삽입
- 두 번째 이미지 (BODY_IMAGE_1): 세 번째 H2 바로 아래에 삽입
- 세 번째 이미지 (BODY_IMAGE_2): 다섯 번째 H2 바로 아래(또는 FAQ 바로 전 H2 아래)에 삽입

【구성순서】도입부 → Direct Answer 핵심 요약 박스 → H2(정의/개요+FEATURED_IMAGE+표) → H2(방법/절차+ol) → H2(주의사항+BODY_IMAGE_1+표) → H2(사례/팁) → H2(마치며/FAQ전+BODY_IMAGE_2) → H2(FAQ: <dl><dt><dd>) → H2(맺음말+RELATED_POSTS_PLACEHOLDER)

HTML만 출력."""

    TITLE_PATTERNS = [
        "{year}년 {keyword} 완벽 정리 | 꼭 알아야 할 핵심 정보",
        "{keyword} 관련 {n}가지 핵심 정보 완벽 정리",
        "{year}년 {keyword} {n}가지 주의사항 알아보기",
        "{keyword}로 알아보는 {n}가지 꿀팁 총정리",
        "{year}년 {keyword} {n}단계 실전 가이드",
    ]

    def __init__(self, site: str = "life"):
        self.site = site
        self.client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        self.model = "gemini-2.5-flash"
        self.cheap_model = "gemini-2.5-flash"
        self.fallback_models = [
            "gemini-2.5-flash",
            "gemini-3-flash-preview",
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite-preview",
        ]

    def _call_gemini(self, system_prompt, user_prompt: str, max_tokens: int = 5000, cheap: bool = False, json_mode: bool = False) -> str:
        """Gemini API 호출 (503/429 발생 시 다중 모델 자동 폴백 및 재시도)"""
        import time

        if isinstance(system_prompt, list):
            system_str = "\n".join([item["text"] for item in system_prompt if "text" in item])
        else:
            system_str = str(system_prompt)

        cfg_kwargs = dict(
            system_instruction=system_str,
            max_output_tokens=max_tokens,
            temperature=0.72,
            thinking_config=types.ThinkingConfig(thinking_budget=0),
            safety_settings=[
                types.SafetySetting(
                    category=types.HarmCategory.HARM_CATEGORY_HARASSMENT,
                    threshold=types.HarmBlockThreshold.BLOCK_NONE
                ),
                types.SafetySetting(
                    category=types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
                    threshold=types.HarmBlockThreshold.BLOCK_NONE
                ),
                types.SafetySetting(
                    category=types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
                    threshold=types.HarmBlockThreshold.BLOCK_NONE
                ),
                types.SafetySetting(
                    category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
                    threshold=types.HarmBlockThreshold.BLOCK_NONE
                ),
            ]
        )
        if json_mode:
            cfg_kwargs["response_mime_type"] = "application/json"

        config = types.GenerateContentConfig(**cfg_kwargs)

        last_error = None
        for m_idx, model_name in enumerate(self.fallback_models):
            for attempt in range(2):
                try:
                    response = self.client.models.generate_content(
                        model=model_name,
                        contents=user_prompt,
                        config=config
                    )
                    return self._clean_response(response.text)
                except Exception as e:
                    last_error = e
                    err_str = str(e).lower()
                    is_retryable = any(
                        term in err_str
                        for term in ["429", "503", "quota", "overloaded", "unavailable", "demand", "resource_exhausted", "not_found", "404"]
                    )
                    if is_retryable:
                        wait = 6 * (attempt + 1)
                        print(f"  [{model_name}] 과부하/제한 감지 → {wait}초 대기 후 재시도/폴백 ({str(e)[:60]})")
                        time.sleep(wait)
                        if "not_found" in err_str or "404" in err_str:
                            break
                    else:
                        raise
        raise last_error

    def _polish_high_ctr_title(self, title: str, keyword: str, recent_titles: list = None) -> str:
        """과거 연도(2020~2025) 오표기 보정 + 최근 제목과 어미 중복 시 클릭 훅 다양화"""
        import random
        clean = re.sub(r'202[0-5]년', '2026년', (title or '').strip())
        if len(clean) < 12:
            clean = f"{keyword} 신청 조건 및 환급 혜택 핵심 확인법"

        if recent_titles:
            recent_endings = {t.strip()[-7:] for t in recent_titles[:10] if len(t.strip()) >= 10}
            if clean[-7:] in recent_endings:
                clean = re.sub(r'(?:실전\s*가이드|핵심\s*가이드|총정리|완벽\s*정리)$', '', clean).rstrip(' ,|·:-')
                alt_tails = [
                    "모르면 손해 보는 핵심 체크포인트",
                    "탈락 피하는 실전 신청 조건",
                    "지금 바로 확인할 금액과 예외 기준",
                    "대상자별 유리한 선택 방법"
                ]
                chosen = next((t for t in alt_tails if t[-7:] not in recent_endings), random.choice(alt_tails))
                if len(clean) + len(chosen) + 2 <= 62:
                    clean = f"{clean}, {chosen}"
        return clean

    def _repair_html(self, html: str) -> str:
        open_tables  = html.count('<table')
        close_tables = html.count('</table>')
        for _ in range(open_tables - close_tables):
            html += '</tbody></table>'
        open_tr  = html.count('<tr')
        close_tr = html.count('</tr>')
        for _ in range(open_tr - close_tr):
            html += '</tr>'
        for tag in ['ul', 'ol']:
            opens  = html.count(f'<{tag}')
            closes = html.count(f'</{tag}>')
            for _ in range(opens - closes):
                html += f'</{tag}>'
        # 모바일 가독성: <table>을 가로 스크롤 래퍼로 감싸고 헤더 대비 강화 (아직 래퍼 없는 표 대상)
        html = re.sub(
            r'<table(?![^>]*kb-wrapped)([^>]*)>',
            r'<div class="wl-table-scroll" style="overflow-x:auto;-webkit-overflow-scrolling:touch;margin:20px 0;"><table data-wl-wrapped="1"\1>',
            html,
            flags=re.IGNORECASE,
        )
        html = re.sub(r'</table>', '</table></div>', html, flags=re.IGNORECASE)
        return html

    def _clean_response(self, text: str) -> str:
        text = re.sub(r'^```html\s*', '', text.strip())
        text = re.sub(r'^```\s*', '', text.strip())
        text = re.sub(r'\s*```$', '', text.strip())
        text = re.sub(r'```html', '', text)
        text = re.sub(r'```', '', text)

        # DOCTYPE, html, head, body, 중첩 article 랩퍼 태그 제거 (워드프레스 테마와 충돌 방지)
        text = re.sub(r'<!DOCTYPE[^>]*>', '', text, flags=re.IGNORECASE)
        text = re.sub(r'</?html[^>]*>', '', text, flags=re.IGNORECASE)
        text = re.sub(r'<head>[\s\S]*?</head>', '', text, flags=re.IGNORECASE)
        text = re.sub(r'</?body[^>]*>', '', text, flags=re.IGNORECASE)
        text = re.sub(r'</?article[^>]*>', '', text, flags=re.IGNORECASE)

        return text.strip()

    def generate_outline(self, keyword_data: dict, recent_titles: list = None) -> dict:
        """Pass 1: High-CTR SEO/GEO 아웃라인 및 썸네일 카피 생성"""
        import random
        keyword = keyword_data["keyword"]
        category = keyword_data["category"]

        hook_styles = [
            "손해·불이익·탈락 방지 경고형 (예: '이 조건 모르면 수십만 원 손해 / 자격 탈락')",
            "구체적 수치·금액·절세 한도 강조형 (예: '연 최대 OOO만 원, OO% 절감 기준')",
            "신청 기간·기한·지금 해야 할 행동 유도형 (예: '마감 전 꼭 챙겨야 할 신청 절차')",
            "대상자·유불리 비교 분석형 (예: '직장인 vs 프리랜서 / OO 가입자별 유리한 선택')",
            "오해와 팩트 반전·예외 조항 짚어주기형 (예: '다들 착각하는 OO 기준, 실제 예외 조건은')"
        ]
        chosen_hook = random.choice(hook_styles)

        avoid_endings = ""
        if recent_titles:
            samples = "\n".join(f"- {t}" for t in recent_titles[:8])
            avoid_endings = f"\n[최근 발행 제목 — 아래 제목과 똑같은 말미('~실전 가이드', '~총정리' 등) 반복 금지!]\n{samples}\n"

        system = """대한민국 최상위 포털(네이버·구글·디스커버) 및 AI 검색(GEO) 전문 수석 에디터입니다. 반드시 유효한 JSON 형식으로만 응답하세요.
핵심 원칙:
1. 현재 시점은 2026년 12월(2026년 연말 ~ 2027년 최신 기준)입니다. 절대 2024년, 2025년 같은 과거 연도를 제목이나 본문에 쓰지 마세요!
2. main_title은 검색창에서 보자마자 클릭할 수밖에 없도록 포커스 키워드를 맨 앞(15자 이내)에 두고, 구체적 금액·수치·대상·숨은 혜택·손해방지 훅을 결합하세요 ('~실전 가이드', '~완벽 정리', '8단계로 쉽게 정리' 같은 상투적 어미 반복 금지!).
3. 썸네일 문구(thumb_badge, thumb_line1, thumb_line2, thumb_sub)에는 이모지(🔥 등)를 절대 넣지 말고 순수 한글·숫자·기호만 작성하세요."""

        user = f"""키워드: "{keyword}" (카테고리: {category}, 기준 시점: 2026년 12월 ~ 2027년 최신)
이번 글 제목 훅 스타일: {chosen_hook}{avoid_endings}

클릭률(CTR)과 체류시간을 극대화하는 아웃라인을 JSON으로 작성하세요:
- main_title: 포커스 키워드 앞배치 + 이번 글 훅 스타일 반영한 참신한 고클릭 제목 (36~54자, 2024년/2025년 절대 금지)
- meta_description: 핵심 결론·수치·포커스 키워드 포함 (130~155자)
- url_slug: 깔끔한 영문 하이픈 슬러그 (45자 이하, 연도 불필요시 생략 또는 2026/2027 사용)
- search_intent: 정보형/거래형/실전행동형
- target_reader: 주요 독자층
- thumb_badge: 8자 이내 카테고리 배지 (이모지 금지! 예: "금융·절세 핵심", "지원금 필수체크", "건강 필수정보")
- thumb_line1: 10자 이내 1줄차 핵심 주제어 (이모지 금지! 예: "연말정산 월세공제")
- thumb_line2: 11자 이내 2줄차 강렬한 혜택·숫자·반전 훅 (이모지 금지! 예: "최대 170만원 환급")
- thumb_sub: 24자 내외 하단 보조 요약문 (이모지 금지!)
- body_card_summary: 26자 내외 본문 요약 카드 핵심 한줄 (이모지 금지!)
- sections: 5~6개 [{{"h2":"","key_points":[],"include_table":bool,"include_list":bool}}]
- faq: 3~4개 [{{"question":"구체적인 질문?","answer_hint":"명쾌한 결론 및 수치 포함 2~3문장 답변"}}]
- lsi_keywords: 5개 배열
- external_links: [{{"anchor":"","url":"https://공신력기관.go.kr","purpose":""}}] 2개
- tags: 5개 배열

JSON만 출력."""

        result = self._call_gemini(system, user, max_tokens=2500, cheap=True, json_mode=True)

        json_match = re.search(r'\{.*\}', result, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group())
            except Exception:
                pass

        now = __import__("datetime").datetime.now()
        cur_year = now.year
        return {
            "main_title": f"{cur_year}년 {keyword} 핵심 조건 및 신청·활용 가이드",
            "meta_description": f"{cur_year}년 최신 기준 {keyword} 대상 조건부터 신청 방법, 놓치기 쉬운 주의사항까지 한눈에 정리했습니다.",
            "thumb_badge": f"{category} 핵심가이드",
            "thumb_line1": keyword[:10],
            "thumb_line2": "핵심 기준 총정리",
            "thumb_sub": f"{cur_year} 최신 기준 필수 체크포인트",
            "body_card_summary": f"{keyword} 신청 전 꼭 확인해야 할 핵심 요약",
            "sections": [{"h2": f"{keyword} 핵심 기준 정리", "key_points": [keyword], "include_table": True, "include_list": True}],
            "faq": [],
            "lsi_keywords": [keyword],
            "tags": [keyword, category]
        }

    def generate_article_body(self, keyword_data: dict, outline: dict) -> str:
        """Pass 2: 본문 작성 + 인간화 통합"""
        keyword = keyword_data["keyword"]
        category = keyword_data["category"]

        if self.site == "worker":
            persona = "당신은 근로기준법 및 직장인 복지/재테크 분야 15년 경력의 인사(HR) 전문 칼럼니스트입니다. 현재 시점은 2026년 12월(2026년 연말 ~ 2027년 최신 기준)이며, 절대 2024년·2025년을 현재 연도로 쓰지 마세요."
        else:
            persona = f"당신은 {category} 및 실생활 자산관리·건강 분야 15년 경력 전문 에디터입니다. 현재 시점은 2026년 12월(2026년 연말 ~ 2027년 최신 개정 기준)이며, 절대 2024년·2025년을 최신 연도로 표기하지 마세요."

        system = [
            {
                "type": "text",
                "text": self._BODY_SYSTEM_STATIC,
                "cache_control": {"type": "ephemeral"}
            },
            {
                "type": "text",
                "text": persona
            }
        ]

        sections_text = json.dumps(outline.get("sections", []), ensure_ascii=False)
        lsi_keywords = ", ".join(outline.get("lsi_keywords", []))
        faq_text = json.dumps(outline.get("faq", []), ensure_ascii=False)

        image_html_1 = (
            f'<figure style="margin:28px 0;text-align:center;">\n'
            f'  <img src="FEATURED_IMAGE" alt="{keyword} 핵심 요약 가이드" style="max-width:100%;height:auto;border-radius:12px;box-shadow:0 4px 16px rgba(0,0,0,0.08);" />\n'
            f'  <figcaption style="font-size:13px;color:#64748b;margin-top:8px;">▲ {keyword} 핵심 기준 요약 브리핑</figcaption>\n'
            f'</figure>'
        )
        image_html_2 = (
            f'<figure style="margin:28px 0;text-align:center;">\n'
            f'  <img src="BODY_IMAGE_1" alt="{keyword} 상세 체크리스트" style="max-width:100%;height:auto;border-radius:12px;box-shadow:0 4px 16px rgba(0,0,0,0.08);" />\n'
            f'  <figcaption style="font-size:13px;color:#64748b;margin-top:8px;">▲ {keyword} 실전 확인 포인트</figcaption>\n'
            f'</figure>'
        )
        image_html_3 = (
            f'<figure style="margin:28px 0;text-align:center;">\n'
            f'  <img src="BODY_IMAGE_2" alt="{keyword} 활용 가이드" style="max-width:100%;height:auto;border-radius:12px;box-shadow:0 4px 16px rgba(0,0,0,0.08);" />\n'
            f'  <figcaption style="font-size:13px;color:#64748b;margin-top:8px;">▲ 알아두면 유익한 {keyword} 실생활 팁</figcaption>\n'
            f'</figure>'
        )

        ext_links = outline.get("external_links", [])
        ext_links_text = json.dumps(ext_links, ensure_ascii=False) if ext_links else "없음"

        user = f"""키워드: "{keyword}" (기준 시점: 2026년 12월 ~ 2027년 최신, 2024년/2025년 언급 절대 금지)
제목: {outline.get('main_title', '')}
검색의도: {outline.get('search_intent', '')}
독자: {outline.get('target_reader', '')}

아웃라인:
{sections_text}

FAQ:
{faq_text}

LSI 키워드: {lsi_keywords}

외부 링크 목록 (인라인 출처 링크로 본문 내 자연스럽게 인용하여 삽입):
{ext_links_text}

이미지 HTML 템플릿:
- 이미지 1 (첫 번째 H2 직후 삽입):
{image_html_1}
- 이미지 2 (세 번째 H2 직후 삽입):
{image_html_2}
- 이미지 3 (다섯 번째 H2 직후 삽입):
{image_html_3}

위 내용으로 2,200자 이상의 깊이 있고 가독성 뛰어난 HTML 블로그 글을 작성하세요. HTML만 출력."""

        result = self._call_gemini(system, user, max_tokens=6000)

        if not result.rstrip().endswith('>'):
            print("  본문이 잘린 것 같습니다. HTML 복구 시도...")
        return re.sub(r'202[0-4]년', '2026년', result)

    def generate_focus_keywords(self, keyword: str, outline: dict) -> list:
        """포커스 키워드 3개 생성 (Haiku - 저렴)"""
        system = """한국 SEO 전문가. JSON 배열로만 응답: ["키워드1", "키워드2", "키워드3"]
1번: 메인 키워드 그대로, 2번: 키워드+조합어, 3번: 키워드+다른조합어"""

        lsi = outline.get("lsi_keywords", [])
        user = f"""메인 키워드: "{keyword}"
LSI 참고: {", ".join(lsi[:5])}
JSON 배열만 출력."""

        try:
            result = self._call_gemini(system, user, max_tokens=150, cheap=True)
            match = re.search(r'\[.*?\]', result, re.DOTALL)
            if match:
                keywords = json.loads(match.group())
                if isinstance(keywords, list) and len(keywords) >= 3:
                    return self._enforce_three_keywords(keyword, keywords[:3])
        except Exception as e:
            print(f"  포커스 키워드 생성 오류: {e}")

        return self._enforce_three_keywords(keyword, [])

    def _enforce_three_keywords(self, keyword: str, kws: list) -> list:
        fallbacks = [keyword, f"{keyword} 방법", f"{keyword} 주의사항",
                     f"{keyword} 비용", f"{keyword} 신청방법", f"{keyword} 조건"]
        result = list(kws)
        for fb in fallbacks:
            if len(result) >= 3:
                break
            if fb not in result:
                result.append(fb)
        final = result[:3]
        print(f"  포커스 키워드: {' | '.join(final)}")
        return final

    def generate_seo_meta(self, outline: dict, keyword: str) -> dict:
        return {
            "title": outline.get("main_title", f"{keyword} 완벽 가이드"),
            "meta_description": outline.get("meta_description", ""),
            "tags": outline.get("tags", [keyword]),
            "focus_keyword": keyword,
            "lsi_keywords": outline.get("lsi_keywords", [])
        }

    def _make_life_inbody_ad(self, slot: str, label: str = "mid") -> str:
        """winone-life.com 본문 중간 수동 애드센스 반응형 코드 (wpautop 줄바꿈 방지용 단일 라인)"""
        return (
            f'\n<div class="wl-ad-container wl-ad-{label}" style="margin:28px auto;text-align:center;clear:both;max-width:100%;overflow:hidden;">'
            f'<span style="display:block;font-size:11px;color:#94a3b8;margin-bottom:6px;letter-spacing:0.5px;">ADVERTISEMENT</span>'
            f'<ins class="adsbygoogle" style="display:block" data-ad-client="ca-pub-6013640549792836" data-ad-slot="{slot}" data-ad-format="auto" data-full-width-responsive="true"></ins>'
            f'<script>(adsbygoogle = window.adsbygoogle || []).push({{}});</script>'
            f'</div>\n'
        )

    def _build_faq_schema(self, outline: dict) -> str:
        """구글 리치 스니펫 및 AI 검색(GEO) 인용을 위한 FAQPage JSON-LD 스키마 생성"""
        faq_items = outline.get("faq", [])
        if not faq_items or not isinstance(faq_items, list):
            return ""
        entities = []
        for item in faq_items[:4]:
            q = (item.get("question") or "").strip()
            a = (item.get("answer_hint") or "").strip()
            if q and a:
                entities.append({
                    "@type": "Question",
                    "name": q,
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": a
                    }
                })
        if not entities:
            return ""
        schema_obj = {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": entities
        }
        return f'\n<script type="application/ld+json">{json.dumps(schema_obj, ensure_ascii=False)}</script>\n'

    def generate_article(self, keyword_data: dict, session=None, recent_titles: list = None) -> dict:
        """전체 글 생성 (아웃라인 → 본문 → 인바디 광고/스키마/추천글 결합)"""
        keyword = keyword_data["keyword"]
        category = keyword_data["category"]

        print("  [1/3] 고클릭(High-CTR) 아웃라인 및 썸네일 카피 생성 중...")
        outline = self.generate_outline(keyword_data, recent_titles=recent_titles)

        print("  [2/3] 심층 SEO/GEO 본문 작성 중...")
        body = self.generate_article_body(keyword_data, outline)

        print("  [3/3] SEO 메타 + 본문 중간 애드센스 + FAQ 스키마 결합 중...")
        seo_meta = self.generate_seo_meta(outline, keyword)

        title = self._polish_high_ctr_title(seo_meta["title"], keyword, recent_titles=recent_titles)
        seo_meta["title"] = title
        print(f"  제목: {title}")

        focus_keywords = self.generate_focus_keywords(keyword, outline)
        if len(focus_keywords) < 3:
            focus_keywords = self._enforce_three_keywords(keyword, focus_keywords)

        body = body.replace("RELATED_POSTS_PLACEHOLDER", "")
        body = self._repair_html(body)

        # winone-life.com 전용: 독자 정독 구간(3번째 H2 앞, 5번째/FAQ H2 앞)에 본문 중간 애드센스 2개 자동 삽입
        if self.site == "life":
            h2_matches = list(re.finditer(r'<h2[^>]*>', body, flags=re.IGNORECASE))
            if len(h2_matches) >= 3:
                idx1 = h2_matches[2].start()
                body = body[:idx1] + self._make_life_inbody_ad("7560847394", "mid-1") + body[idx1:]
            h2_matches_after = list(re.finditer(r'<h2[^>]*>', body, flags=re.IGNORECASE))
            if len(h2_matches_after) >= 5:
                idx2 = h2_matches_after[4].start()
                body = body[:idx2] + self._make_life_inbody_ad("8069934118", "mid-2") + body[idx2:]

        # 면책조항을 글 최상단이 아닌 하단(참고기관 직전)으로 이동하여 첫 화면 이탈률 방지 & 상단 광고 효율 극대화
        disclaimer = DISCLAIMER.get(category, DISCLAIMER["생활정보"])
        references = self._get_references_section(category)
        faq_schema = self._build_faq_schema(outline)

        print("  [관련글] 내부 인기글 및 자매 사이트 추천 글 가져오는 중...")
        related_posts = self._get_related_posts(keyword, category, session=session)

        final_content = body + "\n\n" + related_posts + "\n" + disclaimer + references + faq_schema

        raw_slug = outline.get("url_slug", keyword.replace(" ", "-"))
        raw_slug = re.sub(r'202[0-5]', '2026', raw_slug)

        return {
            "title": seo_meta["title"],
            "content": final_content,
            "meta_description": seo_meta["meta_description"],
            "tags": seo_meta["tags"],
            "focus_keyword": keyword,
            "focus_keywords": focus_keywords,
            "focus_keywords_str": ",".join(focus_keywords),
            "url_slug": raw_slug,
            "category": category,
            "lsi_keywords": seo_meta["lsi_keywords"],
            "thumb_badge": outline.get("thumb_badge", f"{category} 핵심가이드"),
            "thumb_line1": outline.get("thumb_line1", keyword[:10]),
            "thumb_line2": outline.get("thumb_line2", "핵심 기준 총정리"),
            "thumb_sub": outline.get("thumb_sub", seo_meta["title"][:24]),
            "body_card_summary": outline.get("body_card_summary", f"{keyword} 필수 체크포인트")
        }

    def _get_related_posts(self, keyword: str, category: str, session=None) -> str:
        """키워드 유사도 기반 동일 사이트 내부 관련글 최대 3개(+ winone-life 한정 자매 이슈 2개) 매칭"""
        wp_url = os.getenv("WP_URL", "").rstrip("/")
        username = os.getenv("WP_USERNAME")
        app_password = os.getenv("WP_APP_PASSWORD")

        internal_items = ""
        sister_items = ""
        try:
            api_url = f"{wp_url}/wp-json/wp/v2/posts"
            params = {"per_page": 40, "status": "publish", "orderby": "date", "_fields": "title,link"}

            if session:
                resp = session.get(api_url, params=params, timeout=10)
            else:
                credentials = f"{username}:{app_password}"
                token = base64.b64encode(credentials.encode()).decode()
                headers = {"Authorization": f"Basic {token}"}
                resp = requests.get(api_url, headers=headers, params=params, timeout=10)

            if resp.status_code == 200:
                posts = [p for p in resp.json() if "2024년" not in p.get("title", {}).get("rendered", "")]
                if posts:
                    kw_tokens = [w for w in re.sub(r"[^가-힣a-zA-Z0-9\s]", " ", keyword.lower()).split() if len(w) >= 2]
                    scored_posts = []
                    for idx, post in enumerate(posts):
                        raw_t = re.sub(r"<[^>]+>", "", post.get("title", {}).get("rendered", "")).strip()
                        lower_t = raw_t.lower()
                        score = max(0.0, 5.0 - idx * 0.1) + sum(15.0 for tk in kw_tokens if tk in lower_t)
                        scored_posts.append((score, raw_t, post.get("link", "")))
                    scored_posts.sort(key=lambda x: x[0], reverse=True)
                    top_posts = [(t, l) for _, t, l in scored_posts[:3] if t and l]
                    for idx, (t, l) in enumerate(top_posts, 1):
                        internal_items += (
                            f'<li style="margin-bottom:10px;list-style:none;">'
                            f'<a href="{l}" style="display:flex;justify-content:space-between;align-items:center;padding:12px 15px;background:#ffffff;border:1px solid #cbd5e1;border-radius:10px;color:#1e3a8a;font-weight:700;font-size:15px;text-decoration:none;">'
                            f'<span><strong style="color:#2563eb;margin-right:6px;">[함께 읽기 {idx}]</strong> {t}</span>'
                            f'<span style="color:#3b82f6;font-size:13px;white-space:nowrap;margin-left:8px;">보러가기 ➔</span>'
                            f'</a></li>\n'
                        )
        except Exception as e:
            print(f"  관련 글 가져오기 오류: {e}")

        if self.site == "life":
            try:
                b_resp = requests.get(
                    "https://blog.winone-life.com/wp-json/wp/v2/posts",
                    params={"per_page": 3, "_fields": "title,link"},
                    headers={"User-Agent": "Mozilla/5.0"},
                    timeout=6
                )
                if b_resp.status_code == 200:
                    for idx, bp in enumerate(b_resp.json()[:2], 1):
                        bt = re.sub(r"<[^>]+>", "", bp.get("title", {}).get("rendered", ""))
                        bl = bp.get("link", "")
                        if bt and bl:
                            sister_items += (
                                f'<li style="margin-bottom:10px;list-style:none;">'
                                f'<a href="{bl}" target="_blank" rel="noopener" style="display:flex;justify-content:space-between;align-items:center;padding:12px 15px;background:#fffbeb;border:1px solid #fde68a;border-radius:10px;color:#0f172a;font-weight:700;font-size:15px;text-decoration:none;">'
                                f'<span><strong style="color:#d97706;margin-right:6px;">[화제이슈 {idx}]</strong> {bt}</span>'
                                f'<span style="color:#b45309;font-size:13px;white-space:nowrap;margin-left:8px;">자세히 ➔</span>'
                                f'</a></li>\n'
                            )
            except Exception:
                pass

        if not internal_items and not sister_items:
            return ""

        return f"""
<div style="background:linear-gradient(135deg,#f8fafc 0%,#eff6ff 100%);border:1px solid #bfdbfe;padding:22px;margin:32px 0;border-radius:14px;box-shadow:0 2px 8px rgba(37,99,235,0.06);">
<div style="margin-top:0;margin-bottom:14px;font-size:18px;font-weight:800;color:#1e3a8a;">💡 함께 읽으면 돈과 시간을 아끼는 추천 정보</div>
<ul style="margin:0;padding-left:0;">
{internal_items}{sister_items}</ul>
</div>"""

    def _get_references_section(self, category: str) -> str:
        refs = {
            "금융": """
<hr>
<p><small><strong>참고 기관:</strong>
<a href="https://www.fss.or.kr" target="_blank" rel="noopener">금융감독원</a> |
<a href="https://www.kcb.or.kr" target="_blank" rel="noopener">한국신용정보원</a> |
<a href="https://www.nts.go.kr" target="_blank" rel="noopener">국세청</a>
</small></p>""",
            "의학/건강": """
<hr>
<p><small><strong>참고 기관:</strong>
<a href="https://www.mohw.go.kr" target="_blank" rel="noopener">보건복지부</a> |
<a href="https://www.hira.or.kr" target="_blank" rel="noopener">건강보험심사평가원</a> |
<a href="https://health.kdca.go.kr" target="_blank" rel="noopener">질병관리청</a>
</small></p>""",
            "생활정보": """
<hr>
<p><small><strong>참고:</strong>
<a href="https://www.gov.kr" target="_blank" rel="noopener">정부24</a> |
<a href="https://www.bokjiro.go.kr" target="_blank" rel="noopener">복지로</a>
</small></p>"""
        }
        return refs.get(category, refs["생활정보"])
