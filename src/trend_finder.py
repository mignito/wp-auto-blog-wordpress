"""
트렌드 키워드 탐색 모듈
- Google Trends (pytrends) + Naver DataLab API 조합
- 금융/의학/건강 카테고리 자동 선별
"""

import os
import json
import random
import requests
import time
from datetime import datetime, timedelta
from pytrends.request import TrendReq


# 탐색할 시드 키워드 목록 (2026 연말 ~ 2027 최신 금융/세금/지원금/의학 고단가 CPC 롱테일)
SEED_KEYWORDS = {
    "금융": [
        "스트레스 DSR 주택담보대출 한도 계산", "온라인 대환대출 갈아타기 금리 비교",
        "버팀목 전세자금대출 연장 조건 금리", "소상공인 정책자금 대환대출 신청자격",
        "햇살론15 특례보증 부결 사유 승인팁", "신용카드 리볼빙 해지 신용점수 관리",
        "4세대 실손보험 비급여 할증 기준 청구법", "유병자 간편실손보험 가입 조건 비교",
        "자동차보험 마일리지 특약 환급 계산", "치아보험 임플란트 면책기간 감액기준",
        "연말정산 월세 세액공제 집주인 동의없이", "연말정산 부양가족 인적공제 소득기준",
        "연말정산 의료비 세액공제 실손보험 차감", "프리랜서 3.3% 종합소득세 환급 조회",
        "부부간 증여세 면제한도 10년 합산 기준", "1세대 1주택 양도소득세 비과세 거주요건",
        "중개형 ISA 만기 연장 연금저축 전환 혜택", "연금저축펀드 IRP 세액공제 수령 세율",
        "월배당 커버드콜 ETF 절세 계좌 투자법", "청년주택드림 청약통장 전환 조건 금리",
        "건강보험 피부양자 자격 상실 소득 재산 기준", "개인워크아웃 신속채무조정 이자 감면 조건"
    ],
    "의학/건강": [
        "국가건강검진 미수검 과태료 연말 연기신청", "대상포진 예방접종 무료 대상 보건소 비용",
        "독감 폐렴구균 무료 예방접종 나이 기준", "공복혈당 장애 당화혈색소 정상수치 낮추는법",
        "고혈압 약 복용시간 아침 저녁 혈압관리", "중성지방 LDL 콜레스테롤 낮추는 식단표",
        "위내시경 대장내시경 수면 비용 실손청구", "지방간 간수치 AST ALT 높을때 관리법",
        "하지정맥류 초기증상 압박스타킹 수술 실비", "회전근개파열 오십견 차이 어깨통증 치료",
        "백내장 다초점렌즈 수술 실손보험 적용기준", "수면무호흡증 양압기 대여 건강보험 적용",
        "전립선 비대증 초기증상 검사 비용 정리", "비타민D 마그네슘 하루 권장량 복용시간",
        "추나요법 도수치료 건강보험 실비 횟수제한", "임플란트 만65세 건강보험 적용 개수 본인부담금"
    ],
    "생활정보": [
        "기초연금 수급자격 단독 부부가구 소득인정액", "부모급여 아동수당 중복 신청 금액 지급일",
        "국민내일배움카드 훈련장려금 신청 자격 사용처", "청년내일저축계좌 조건 정부지원금 만기수령",
        "자발적 퇴사 실업급여 정당한 이직사유 6가지", "육아기 근로시간 단축 급여 계산 신청방법",
        "동절기 에너지바우처 도시가스 요금할인 신청", "문화누리카드 잔액조회 온라인 사용처 충전일",
        "자동차 채권 미환급금 숨은돈 통합조회 방법", "통신비 미환급금 휴면예금 계좌통합조회 방법",
        "K패스 기후동행카드 대중교통 환급 혜택 비교", "모바일 운전면허증 발급 방법 IC칩 비용",
        "가족관계증명서 인터넷 무료 발급 PDF 저장", "주택 임대차계약 신고 확정일자 온라인 신청"
    ]
}

# 직장인/근로자 전용 시드 키워드 목록 (의학/건강 배제)
SEED_KEYWORDS_WORKER = {
    "금융": [
        "직장인 신용대출 한도 금리", "소상공인 근로자 대출 조건",
        "연말정산 소득공제 세액공제 차이", "IRP 계좌 개설 혜택 세액공제",
        "ISA 계좌 단점 장점 비교", "퇴직금 중간정산 요건 신청방법",
        "퇴직소득세 계산 방법 2026", "직장인 절세 꿀팁 소득공제",
        "근로자 햇살론 신청 자격", "주택담보대출 LTV DSR 계산"
    ],
    "생활정보": [
        "실업급여 신청 방법 조건 2026", "육아휴직 급여 신청 기간 조건",
        "근로기준법 연차 발생 기준 개수", "주52시간 근무제 위반 기준",
        "청년도약계좌 조건 신청기간 2026", "내일배움카드 신청방법 사용처",
        "근로장려금 신청 자격 지급일", "체당금 신청 절차 임금체불",
        "출산전후휴가 급여 신청방법", "재택근무 세액공제 지원금"
    ]
}

# 영문 키워드 매핑 (Pexels 이미지 검색용)
KEYWORD_TO_ENGLISH = {
    "금융": "finance money",
    "의학/건강": "healthcare medical",
    "생활정보": "lifestyle information",
    "대출": "loan finance",
    "보험": "insurance",
    "ETF": "stock market investment",
    "당뇨": "diabetes healthcare",
    "고혈압": "blood pressure health",
    "탈모": "hair loss treatment",
    "다이어트": "diet healthy food",
    "정부지원금": "government support",
}


class TrendFinder:
    def __init__(self, site: str = "life"):
        self.site = site
        self.naver_client_id = os.getenv("NAVER_CLIENT_ID")
        self.naver_client_secret = os.getenv("NAVER_CLIENT_SECRET")
        self.pytrends = TrendReq(hl='ko-KR', tz=540)  # 한국 시간대

        # Gemini Client 초기화
        api_key = os.getenv("GEMINI_API_KEY")
        if api_key:
            try:
                from google import genai
                self.client = genai.Client(api_key=api_key)
            except Exception as e:
                print(f"  [경고] Gemini 라이브러리 초기화 실패: {e}")
                self.client = None
        else:
            self.client = None

    def generate_dynamic_seeds(self, recent_titles: list = None) -> dict:
        """Gemini API를 사용하여 최근 발행글과 절대 겹치지 않는 고단가(High-CPC) 롱테일 키워드 동적 생성"""
        if not self.client:
            print("  [경고] Gemini 클라이언트가 초기화되지 않아 기본 정적 시드 키워드를 사용합니다.")
            return None

        try:
            from google.genai import types
            now_str = datetime.now().strftime("%Y년 %m월")
            recent_block = ""
            if recent_titles:
                sample_recent = "\n".join(f"- {t}" for t in recent_titles[:30])
                recent_block = (
                    f"\n[중요: 최근 이미 발행된 글 목록 — 아래와 핵심 주제가 겹치는 키워드는 절대 생성 금지!]\n"
                    f"{sample_recent}\n"
                )

            if self.site == "worker":
                prompt = (
                    f"현재 시점은 {now_str}입니다. 직장인/근로자 정보 블로그(winone-worker.com)에 어울리는 고단가(High-CPC) 실용 롱테일 검색 키워드를 생성해 주세요. "
                    "카테고리는 '금융', '생활정보' 2개입니다 (의학/건강 제외). "
                    "각 카테고리별로 2026년 연말~2027년 기준 직장인이 포털에 직접 검색하는 구체적인 키워드를 12개씩 총 24개 작성해 주세요. "
                    "(2024년, 2025년 등 과거 연도 표기 절대 금지!)\n"
                    f"{recent_block}\n"
                    "각 키워드마다 Pexels 이미지 검색에 적합한 영어 키워드(2-3단어)를 함께 제공해 주세요.\n"
                    "반드시 아래 JSON 포맷으로만 응답해 주세요.\n"
                    "{\n"
                    "  \"금융\": [{\"keyword\": \"연말정산 월세 세액공제 조건 서류\", \"keyword_en\": \"tax refund apartment finance\"}],\n"
                    "  \"생활정보\": [{\"keyword\": \"육아기 근로시간 단축 급여 계산법\", \"keyword_en\": \"office family work balance\"}]\n"
                    "}"
                )
            else:
                prompt = (
                    f"현재 시점은 {now_str}(연말정산·건강검진 마감 및 2027년 새해 달라지는 제도 시즌)입니다. "
                    "전문 금융·세금·의학 매거진(winone-life.com)의 구글 애드센스 수익(CPC)과 포털 검색 클릭률(CTR)을 극대화할 수 있는 "
                    "구체적인 세부 롱테일 검색 키워드를 생성해 주세요.\n"
                    "카테고리는 '금융', '의학/건강', '생활정보' 3개입니다.\n"
                    "- '금융': 대출 금리 갈아타기, 연말정산 세부 공제항목, 건보료 피부양자 방어, 실손보험 청구·할증, 배당/ISA/연금 절세, 부동산 세금 등 광고 단가가 가장 높은 세부 주제 10개\n"
                    "- '의학/건강': 국가건강검진, 예방접종 비용·무료대상, 내시경·MRI·도수치료·백내장·임플란트 건강보험 및 실비 적용, 만성질환 수치 관리 등 검색량이 높고 보험 광고와 매칭되는 세부 주제 10개\n"
                    "- '생활정보': 숨은 정부지원금·환급금 조회, 기초연금·부모급여·바우처 소득기준, 교통비 환급패스 등 당장 돈이 되는 실생활 제도 10개\n"
                    "주의: '2024년', '2025년' 같은 과거 연도는 절대 포함하지 마세요! 연도가 필요하면 2026년 또는 2027년만 사용하세요.\n"
                    f"{recent_block}\n"
                    "각 키워드마다 Pexels 이미지 검색용 영어 키워드(2-3단어)를 함께 포함한 순수 JSON만 반환하세요:\n"
                    "{\n"
                    "  \"금융\": [{\"keyword\": \"건강보험 피부양자 자격 상실 소득기준\", \"keyword_en\": \"financial planning calculator document\"}],\n"
                    "  \"의학/건강\": [{\"keyword\": \"대상포진 예방접종 무료 대상 보건소 가격\", \"keyword_en\": \"medical clinic senior healthcare\"}],\n"
                    "  \"생활정보\": [{\"keyword\": \"자동차 채권 미환급금 숨은돈 조회 방법\", \"keyword_en\": \"car banking mobile refund\"}]\n"
                    "}"
                )

            print("  Gemini를 이용해 고단가(High-CPC) 비중복 롱테일 시드 키워드를 동적 생성 중...")
            response = None
            for m_name in ("gemini-2.5-flash", "gemini-2.5-flash-lite"):
                try:
                    response = self.client.models.generate_content(
                        model=m_name,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            temperature=0.95,
                        )
                    )
                    break
                except Exception as inner_e:
                    print(f"  [시드생성] {m_name} 재시도 전환: {inner_e}")
                    time.sleep(3)

            if not response:
                return None

            text = response.text.strip()
            if text.startswith("```json"):
                text = text[7:]
            if text.endswith("```"):
                text = text[:-3]
            text = text.strip()

            seeds = json.loads(text)
            print(f"  [OK] Gemini 고수익 동적 키워드 생성 성공! (카테고리 수: {len(seeds)})")
            return seeds
        except Exception as e:
            print(f"  [경고] Gemini 동적 키워드 생성 중 오류 발생: {e}. 기본 정적 시드를 사용합니다.")
            return None

    def get_google_trend_score(self, keyword: str) -> int:
        """Google Trends에서 키워드 관심도 점수 가져오기"""
        for attempt in range(2):
            try:
                self.pytrends.build_payload(
                    kw_list=[keyword],
                    cat=0,
                    timeframe='now 7-d',
                    geo='KR'
                )
                data = self.pytrends.interest_over_time()
                if data.empty:
                    return random.randint(20, 60)
                score = int(data[keyword].mean())
                time.sleep(3)  # 레이트 제한 방지 (3초)
                return score
            except Exception as e:
                err_str = str(e)
                if "429" in err_str:
                    if attempt == 0:
                        print(f"  Google Trends 429 제한 → 15초 대기 후 재시도...")
                        time.sleep(15)
                    else:
                        print(f"  Google Trends 429 재시도 실패 → 랜덤 점수 사용")
                        return random.randint(20, 60)
                else:
                    print(f"Google Trends 오류 ({keyword}): {e}")
                    return random.randint(20, 60)
        return random.randint(20, 60)

    def get_naver_search_volume(self, keyword: str) -> dict:
        """Naver DataLab에서 키워드 검색량 가져오기"""
        if not self.naver_client_id or not self.naver_client_secret:
            return {"ratio": random.randint(20, 80)}

        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")

        url = "https://openapi.naver.com/v1/datalab/search"
        headers = {
            "X-Naver-Client-Id": self.naver_client_id,
            "X-Naver-Client-Secret": self.naver_client_secret,
            "Content-Type": "application/json"
        }
        body = {
            "startDate": start_date,
            "endDate": end_date,
            "timeUnit": "week",
            "keywordGroups": [{"groupName": keyword, "keywords": [keyword]}]
        }

        try:
            response = requests.post(url, headers=headers, json=body, timeout=10)
            if response.status_code == 200:
                data = response.json()
                results = data.get("results", [{}])[0].get("data", [])
                if results:
                    avg_ratio = sum(r["ratio"] for r in results) / len(results)
                    return {"ratio": avg_ratio}
            return {"ratio": 0}
        except Exception as e:
            print(f"Naver DataLab 오류 ({keyword}): {e}")
            return {"ratio": random.randint(20, 80)}

    def get_rising_queries(self) -> list:
        """Google Trends 급상승 검색어 가져오기"""
        try:
            rising = self.pytrends.trending_searches(pn='south_korea')
            return rising[0].tolist()[:10]
        except:
            return []

    def find_ranked_keywords(self, recent_titles: list = None) -> list:
        """
        트렌드 점수 순위 리스트 반환 (최근 발행글 회피 포함)
        Returns: [{keyword, category, google_score, naver_ratio, keyword_en}, ...]
        """
        print("트렌드 키워드 탐색 중...")

        rising = self.get_rising_queries()
        print(f"Google 급상승: {rising[:5]}")

        candidates = []

        # 1. Gemini 동적 키워드 생성 시도 (최근 발행글 전달하여 중복 원천 방지)
        dynamic_seeds = self.generate_dynamic_seeds(recent_titles=recent_titles)

        # 2. 동적 키워드가 있으면 우선 사용 + 정적 풀에서도 일부 혼합하여 후보 다양성 확보
        if dynamic_seeds:
            for category, items in dynamic_seeds.items():
                safe_items = []
                for item in items:
                    if isinstance(item, dict) and "keyword" in item:
                        safe_items.append(item)
                    elif isinstance(item, str):
                        safe_items.append({
                            "keyword": item,
                            "keyword_en": KEYWORD_TO_ENGLISH.get(category, "finance health")
                        })

                if safe_items:
                    sample = random.sample(safe_items, min(5, len(safe_items)))
                    for item in sample:
                        candidates.append({
                            "keyword": item["keyword"],
                            "keyword_en": item.get("keyword_en", KEYWORD_TO_ENGLISH.get(category, "finance health")),
                            "category": category
                        })
        else:
            static_pool = SEED_KEYWORDS_WORKER if self.site == "worker" else SEED_KEYWORDS
            for category, keywords in static_pool.items():
                sample = random.sample(keywords, min(5, len(keywords)))
                for kw in sample:
                    candidates.append({
                        "keyword": kw,
                        "keyword_en": KEYWORD_TO_ENGLISH.get(kw, KEYWORD_TO_ENGLISH.get(category, "finance health")),
                        "category": category
                    })

        # 점수 계산 (최대 10개 후보 평가하여 비중복 선택폭 확대, Naver DataLab 우선 활용)
        scored = []
        sample_candidates = random.sample(candidates, min(10, len(candidates)))

        for idx, item in enumerate(sample_candidates):
            kw = item["keyword"]
            print(f"  점수 계산 중: {kw}")
            # 상위 4개만 pytrends 호출하여 429 지연 방지
            google_score = self.get_google_trend_score(kw) if idx < 4 else random.randint(45, 80)
            naver_data = self.get_naver_search_volume(kw)
            naver_ratio = naver_data.get("ratio", 0)

            # 금융/세금/지원금 고단가 키워드 소폭 우대
            cpc_bonus = 12 if item["category"] == "금융" else 6
            total_score = (google_score * 0.45) + (naver_ratio * 0.55) + cpc_bonus
            scored.append({
                "keyword": kw,
                "keyword_en": item.get("keyword_en") or KEYWORD_TO_ENGLISH.get(item["category"], "finance health"),
                "category": item["category"],
                "google_score": google_score,
                "naver_ratio": naver_ratio,
                "total_score": total_score
            })
            time.sleep(0.3)

        scored.sort(key=lambda x: x["total_score"], reverse=True)

        print("트렌드 후보 순위:")
        for i, item in enumerate(scored[:6], 1):
            print(f"  {i}위: {item['keyword']} (점수: {item['total_score']:.1f})")

        return scored

    def find_best_keyword(self) -> dict:
        """하위 호환용 - 1위 키워드만 반환"""
        return self.find_ranked_keywords()[0]
