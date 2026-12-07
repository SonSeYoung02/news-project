# 뉴스 수집·뷰어

여러 **Source**에서 AI·IT 기사를 모아 한국어로 번역하고, 기사 목록과 오늘의 AI 브리핑으로 보여 주는 서비스의 공통 언어다.

## 언어

### 기사와 분류

**Article (기사)**:
**Source** 하나에서 가져온 개별 뉴스·글 한 건이다.
_Avoid_: post, item, 뉴스

**Source (출처)**:
**Article**을 가져온 수집 경로다. 그 기사를 실제로 쓴 언론사나 저자가 아니다.
_Avoid_: publisher, 언론사, 수집처

**Summary (요약)**:
**Source**가 **Article**에 원래 붙여 제공한 요약문이다. 서비스가 AI로 생성한 요약은 존재하지 않는다.
_Avoid_: AI 요약, 분석 요약

**Category (카테고리)**:
**Article**의 대분류로, `AI`와 `IT` 중 하나다. 모든 **Article**은 정확히 하나의 **Category**를 가지며, 그 값은 기사를 가져온 **Source**의 수집 경로(섹션·검색어)가 정한다.
_Avoid_: major category, 대분류 컬럼명, section

**Topic (주제)**:
**Category** 아래의 소분류로, **Briefing**에서 기사를 고르게 섞는 단위다. **Category**와 달리 없어도 되며, **Source**가 제공할 때만 붙는다.
_Avoid_: sub category, 소분류 컬럼명

### 번역

**Translation (번역)**:
외국어 **Article**의 제목과 본문을 한국어로 옮긴 결과다. 원문 내용이 바뀌면 새 **Translation**이 필요하며, 한국어 **Source**의 **Article**에는 필요 없다.
_Avoid_: 현지화, localization

### 브리핑

**Briefing (브리핑)**:
최근 24시간의 AI **Category** **Article** 가운데 **Source**와 **Topic**이 고르게 섞이도록 고른 최대 N건의 묶음이다. 저장되지 않고 요청할 때 만들어진다.
_Avoid_: digest, 요약 목록

### 폐기된 용어

**Analysis (분석)**:
폐기된 개념이다. AI가 **Article**의 **Summary**·**Category**를 다시 매기던 결과를 가리켰으나 더 이상 만들지 않는다. 새 문서·이슈·코드에서 사용하지 않는다.
