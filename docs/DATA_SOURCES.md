# Housing 데이터 소스 조사

2026-12-07 KST. **문서 확인**은 제공 계약의 확인이며, **웹 열람**은 해당 공개 페이지에 대한 조사 도구의 응답이다. **PC 실측**은 Windows의 Python에서 HTTP·파일 내용을 확인한 결과다. 웹 도구가 표시한 검색 스냅샷은 그것으로 표기한다. API 키가 필요한 소스는 업무 데이터를 호출하지 않았다. HTML의 목록·상세·첨부를 따로 확인하며, 브라우저 자바스크립트 전후를 비교하지 못한 경우 렌더링 요구를 미확인으로 기록했다.

robots.txt는 해당 호스트·사용자 에이전트·경로의 운영 정책이다. 데이터 라이선스와 이용약관은 별도로 적용된다. `403`, 차단 페이지, 비정상 robots 응답과 연결 종료는 접근 제한/미확인으로 기록한다. 우선순위 1은 Phase 1 첫 검증, 2는 후속 보완, 보류는 이용권한 또는 지원 Phase가 마련된 뒤 검토한다. 난이도는 응답·ID·권한·변경 추적의 상대 비교다.

## 공공임대 사이트 8곳

| 소스·공식 URL | 공식 API·인증 | HTML·렌더링·첨부 | 자동 수집 범위·실측·제한 | 권장 방식·우선순위 |
|---|---|---|---|---|
| [LH청약플러스 임대주택](https://apply.lh.or.kr/lhapply/apply/wt/wrtanc/selectWrtancList.do?mi=1026) | [분양임대공고문 REST/JSON 15058530](https://www.data.go.kr/data/15058530/openapi.do). `ServiceKey` 및 활용신청 필요. | 웹 열람에서 목록 행·상태·첨부 표시 확인. 웹 렌더링 차이와 실제 파일 응답은 미확인. | API 카탈로그는 이용허락 제한 없음. [robots](https://apply.lh.or.kr/robots.txt) PC HTTP 200, 로그인 및 `/lhapply/lhFile.do`, `/lhapply/apply/csvc/lhFile.do` 제한. 카탈로그 JSON은 PC에서 200·파싱 성공. 업무 API 미호출. | 공식 API 우선, 원본 공고번호·상세 URL 보존. 첨부는 허용된 공식 링크 또는 수동 취득. **1 / 중** |
| [HUG 든든전세주택](https://m.khug.or.kr/jeonse/web/s07/s070102.jsp?cur_page=1) | 실시간 모집공고 공개 API 미발견. [공식 분기 배포 파일 15139525](https://www.data.go.kr/data/15139525/fileData.do)는 키 없이 다운로드 가능 실측. | 목록은 검색 스냅샷에 표시됐고 웹 도구 직접 열람은 불가. 렌더링 미확인. 공개 [공고 PDF](https://www.khug.or.kr/hug/homepage_file_upload/jeonse_notice_260529.pdf)는 PC 200·파싱 성공. | 포털 파일 이용허락 제한 없음. [HUG 저작권·공공데이터 정책](https://www.khug.or.kr/hug/web/cs/hg/cshg000023.jsp)과 [robots](https://www.khug.or.kr/robots.txt) 확인. PC CSV 수집·파싱 4,884행. 공개 파일 이용과 실시간 게시판 반복 수집의 범위는 별개로 판단한다. | 공개 CSV 수동 가져오기부터. 파일에 고유 주택 ID와 상세 주소 컬럼이 없어 공고·주택을 임의 병합하지 않는다. **1 / 중** |
| [GH 주택청약·임대센터](https://apply.gh.or.kr/sb/sr/sr7150/selectPbancRentHouseList.do) | 주거용 실시간 임대 공고 API 미발견. [15112599](https://www.data.go.kr/data/15112599/fileData.do)는 카탈로그 설명상 단지 내 상가 공고 중심이다. | 웹 도구가 목록 행까지 열람. [상세 표본](https://apply.gh.or.kr/sb/sr/sr7150/selectPbancDetailView.do?pbancKndCd=01&pbancNo=864)은 공개 페이지 증거가 있고 PDF/HWP 표시가 있다. 동적 동작·PC 파일 수신 미확인. | [robots](https://apply.gh.or.kr/robots.txt) PC HTTP 200, 전역 허용 표시. 임대 청약센터 반복 수집의 이용 허락·한도는 확인되지 않았다. 자동 데이터 수집 미실행. | 마이홈에서 GH 발행 공고의 표본 누락부터 확인. 허용 확인 후 공개 게시판, 그 전에는 원문 수기 확인. **2 / 중** |
| [iH 인천도시공사 분양·임대 공고](https://www.ih.co.kr/main/sale_lease/notice.jsp) | [분양임대 공고 REST/JSON 15149725](https://www.data.go.kr/data/15149725/openapi.do). `serviceKey` 및 시작·종료일 필수. | 직접 공고 링크는 웹 도구 열람 실패. [인천광역주거복지센터 iH 탭](https://www.ihwc.or.kr/recruit/recruitList.do?ccr_cd=ih) 목록과 원문 링크는 열람했다. 원문 렌더링·첨부 미확인. | API는 [공공누리 제2유형](https://www.kogl.or.kr/info/licenseType2.do), 출처 표시·비상업 이용. [본사 robots](https://www.ih.co.kr/robots.txt) PC 연결 재설정 10054, HTTP 응답 없음. 업무 API 미호출. | 날짜로 공식 API 조회, 공고 종류와 발표 분류. 타 소스와 대조. **2 / 중** |
| [SH 서울주택도시개발공사 주택임대](https://www.i-sh.co.kr/app/lay2/program/S1T294C297/www/brd/m_247/list.do?multi_itm_seq=2) | 실시간 주택임대공고 API 미발견. [공고홍보내역 15170548](https://www.data.go.kr/data/15170548/fileData.do)은 공고 홍보·신문공고 의뢰 기록이다. | 웹 도구에는 SH 주택임대 게시판 스냅샷이 있었고 [서울주거포털 SH 목록](https://housing.seoul.go.kr/site/main/sh/publicLease/list?sc=titl&splyCd=07)에도 공고 행이 확인됐다. 렌더링·PC 첨부 다운로드 미확인. | [SH robots](https://www.i-sh.co.kr/robots.txt) PC 200. 일반 규칙이 `/upload` 등을 제한하고 여러 AI 에이전트에 전면 제한을 명시. 자체 HTML 크롤링의 허용 근거는 미확인. | 마이홈에서 발행처 범위 대조, 서울주거포털 및 공식 파일 수기 확인. **2 / 중~상** |
| [서울시 청년안심주택](https://soco.seoul.go.kr/youth/main/main.do) | 모집공고 API 미발견. [서울시 공공임대 공실률 데이터](https://data.seoul.go.kr/dataList/OA-21308/A/1/datasetView.do)는 공실 통계다. | 웹 도구로 홈페이지와 [모집공고 상세 표본](https://soco.seoul.go.kr/youth/bbs/BMSR00015/view.do?boardId=6925&menuNo=400008&optn1=2026-12-03) 열람. PDF 링크 확인. 단지 검색의 JS 의존성과 파일 바이트는 미확인. | [robots](https://soco.seoul.go.kr/robots.txt) PC 403. [서울시 저작권 정책](https://www.seoul.go.kr/helper/copyright.do)은 개별 이용 조건과 미표시 자료의 협의를 안내한다. 민간 공고 작성자 권리도 확인 필요. 자동 수집 미실행. | 공공 공고는 SH·마이홈과 비교, 민간 공고는 수기 링크. **2 / 상** |
| [마이홈 입주자 모집공고](https://www.myhome.go.kr/hws/portal/sch/selectRsdtRcritNtcView.do) | [공공주택 모집공고 REST/JSON 15108420](https://www.data.go.kr/data/15108420/openapi.do). `serviceKey`, 활용신청 필요. | 검색 스냅샷에 목록·상세 화면이 있으나 웹 도구 직접 열람 실패. 검색 결과·렌더링 미확인. 공개 색인에 첨부 PDF 링크가 있으나 PC 파일은 미시험. | API 이용허락 제한 없음. [robots](https://www.myhome.go.kr/robots.txt) PC 200에서 일반 에이전트 그룹에 제한 지시가 없었다. [마이홈 공공데이터 정책](https://www.myhome.go.kr/hws/portal/cont/selectOpenPublicDataView.do)은 비공개·제3자 권리 자료 제외. 업무 API 미호출. | 광역·시군구 조회와 발행기관별 출처 매핑. 공고 ID·공급 항목·첨부 반환 필드를 첫 실호출에서 검증. **1 / 중** |
| [청약홈](https://www.applyhome.co.kr/) | [한국부동산원 분양정보 15098547](https://www.data.go.kr/data/15098547/openapi.do)·[기술문서](https://www.reb.or.kr/reb/na/ntt/selectNttInfo.do?mi=10251&bbsId=1268&nttSn=79889). 포털 인증키 필요. | 웹 도구 홈 응답에는 본문 1줄만 확인. JS 의존 가능성, 실제 목록 렌더링과 첨부 다운로드 미확인. | API 이용허락 제한 없음. 개발 자동승인, 운영 심의승인, 문서상 개발 40,000. [robots](https://www.applyhome.co.kr/robots.txt) PC 200이지만 HTML 반환, 규칙 미확인. API 미호출. | 공공지원 민간임대 등 해당 상품 유형과 공급주체를 분류한 뒤 공식 API 보완. 공공임대 전체를 대표하지 않는다. **2 / 중** |

## 일반 부동산 플랫폼 6곳

아래 6곳의 일반 이용자용 **매물 조회** 공개 API와 해당 문서를 공식 채널에서 확인하지 못했다. 중개사 매물 등록·광고 상품·제휴 가능성과 조회 권한은 각각 검토한다. HTML 매물과 첨부는 반복 수집을 실행하지 않았다. 본문이 적은 응답은 렌더링을 확인한 것으로 취급하지 않는다.

| 플랫폼·공식 URL | API 문서·인증 | HTML·렌더링·첨부 | 정책·실측·제한 | 권장 경로·우선순위 |
|---|---|---|---|---|
| [네이버페이 부동산](https://new.land.naver.com/) | 공개 조회 문서·인증 방식 미확인. | 웹 도구 홈 열람 실패. 렌더링·첨부 미확인. | [네이버 정책](https://policy.naver.com/policy/disclaimer.html)은 명시 예외 외 자동 접속·수집 제한. 부동산 제공 주체와 [네이버파이낸셜 약관](https://pay.naver.com/member/terms-policy/naver-financial-service)도 확인. [robots 요청](https://new.land.naver.com/robots.txt)은 차단 안내 HTML로 이동해 최종 200. | 사용자가 확인한 링크·비민감 요약을 수기로 등록하거나 허가된 데이터 계약 검토. **보류 / 상** |
| [KB부동산](https://kbland.kr/) | 공개 매물/시세 조회 문서·인증 방식 미확인. | 웹 도구 홈 5줄, 매물 DOM·렌더링·첨부 미확인. | [KB 이용약관](https://img2.kbstar.com/obj/ocommon/250624_kbland_full.pdf#page=7)은 허락·제휴 없는 정보 도용에 웹 크롤링을 포함한다. [robots](https://kbland.kr/robots.txt) 응답 없이 연결 종료. | 수기 시세 근거 또는 계약된 시세 공급. **보류 / 상** |
| [호갱노노](https://hogangnono.com/) | 공개 매물 조회 문서·인증 방식 미확인. [중개사 상품](https://ceo.hogangnono.com/intro) 확인. | 웹 도구 홈 열람 실패. 렌더링·첨부·일반 이용약관 본문 미확인. | [robots](https://hogangnono.com/robots.txt) PC 200, 일반 에이전트에 전면 제한. 자동 수집 근거 없음. | 공식 승인·제휴나 수기 링크. **보류 / 상** |
| [직방](https://www.zigbang.com/) | 공개 매물 조회 문서·인증 방식 미확인. | 웹 도구 홈 열람 실패. 렌더링·첨부 미확인. | [서비스 이용약관 제14조](https://static.zigbang.net/terms/terms-of-use/latest/)의 지재권·영리 이용 관련 제한을 확인. 개인 자동 수집 허용 근거 미확인. [robots](https://www.zigbang.com/robots.txt) PC 403. | 정식 제휴 또는 사용자 수기 입력. **보류 / 상** |
| [다방](https://www.dabangapp.com/) | 공개 매물 조회 문서·인증 방식 미확인. | 웹 도구 홈 3줄, 매물 DOM·렌더링·첨부 미확인. | [약관](https://static.dabangapp.com/html/useragreement.html)의 콘텐츠 권리 조항 확인. [robots](https://www.dabangapp.com/robots.txt) PC 200으로 `/room`, `/complex`, `/search`, `/sales` 등 제한. | 정식 제휴 또는 사용자 수기 입력. **보류 / 상** |
| [당근부동산](https://www.daangn.com/kr/realty/) | 공개 매물 조회 문서·인증 방식 미확인. | 웹 도구는 과거 페이지 스냅샷을 표시. 현재 매물 DOM·렌더링·첨부 미확인. | [부동산 이용약관](https://www.daangn.com/wv/faqs/35401)은 사전 승인 없는 자동 매물 수집·복제·가공을 제한한다. [robots](https://www.daangn.com/robots.txt) PC 200, 검색·AI 에이전트 및 경로별 제한 확인. | 승인 경로 또는 사용자 수기 입력으로 운영. **보류 / 상** |

## 국토부 실거래가 API

| 항목 | 결과 |
|---|---|
| 공식 URL·문서 | [실거래가공개시스템](https://rt.molit.go.kr/), [아파트 매매 상세 15126468](https://www.data.go.kr/data/15126468/openapi.do), [매매 기본 15126469](https://www.data.go.kr/data/15126469/openapi.do), [전월세 15126474](https://www.data.go.kr/data/15126474/openapi.do) |
| 접근·조건 | REST/XML, 공공데이터포털 활용신청·키와 법정동 앞 5자리, 계약년월 `YYYYMM`. 웹 도구로 홈은 열람됐으며 거래 조회 화면 동적 동작과 다운로드는 미시험. [공식 파일 안내](https://www.data.go.kr/data/3050988/fileData.do)는 조건별 CSV/Excel 다운로드를 안내한다. 웹 robots는 PC 404. |
| 실측·우선순위 | 명세 확인, 키가 필요한 거래 응답 미호출. Phase 3 **높음 / 중**. 한 지역·한 달에서 해제·층·동·면적·거래유형 필드와 조회 종료 조건을 검증한다. |

## K-apt 공식 API

| 항목 | 결과 |
|---|---|
| 공식 URL·문서 | [K-apt 관리비](https://www.k-apt.go.kr/apiinfo/index/apiIndexSearch.do), [단지 기본 15058453](https://www.data.go.kr/data/15058453/openapi.do), [공용관리비 15057937](https://www.data.go.kr/data/15057937/openapi.do), [개별사용료 15059469](https://www.data.go.kr/data/15059469/openapi.do), [장기수선충당금 15059160](https://www.data.go.kr/data/15059160/openapi.do) |
| 접근·조건 | REST/JSON, 포털 활용신청·키 필요. 각 명세의 이용허락 및 승인 한도를 적용한다. 웹 도구에서 관리비 화면과 Excel 버튼을 열람했다. 조회 JS와 Excel 파일 응답은 미시험. [robots](https://www.k-apt.go.kr/robots.txt) PC 응답 본문이 불완전해 파싱하지 않았다. |
| 실측·우선순위 | 명세 확인, 업무 응답 미호출. Phase 3 **높음 / 중**. 단지코드와 공개 기준월로 검증한다. 단지 관리비·설비 데이터와 특정 차량의 등록 허용·세대별 실제 요금을 별도 근거로 관리한다. |

### Phase 3 공개 파일 실측

2026-12-26 KST 후속 확인에서 두 단지의 2026년 8~10월 전월세와 2~10월 매매 CSV를 국토부 공식 다운로드 각 1회로 확보했다. K-apt에서 두 단지 8월과 부천 10월의 주거전용면적별 값을 확인했다. 광명 10월은 공개 화면에서 금액이 비어 있어 미확인으로 남겼다. 반복 조회나 자동 수집을 등록하지 않았다. [실거래가 자료제공](https://rt.molit.go.kr/pt/xls/xls.do?mobileAt=v) · [K-apt 관리비 화면](https://www.k-apt.go.kr/apiinfo/goApiInfoSearch.do)

2026-12-26 KST에 각 사이트의 공식 화면에서 부천 래미안부천중동과 광명역푸르지오의 2026년 9월 전월세·관리비 CSV를 각각 한 번 받았다. 국토부 전월세 내보내기에 단지명·법정동·지번·전용면적·계약일·금액이 포함됐다. K-apt의 면적별 관리비는 주거전용면적 기준으로 화면에서 확인했으며, 화면 표시와 CSV의 반올림 전 수치는 다를 수 있다. 비교 결과는 기준월과 합계의 구성 항목을 보존한다. 세대별 실제 부과액은 미확인이다. 실측은 화면의 공개 다운로드로 제한했다. 기존 robots 확인 결과는 위 표에 기록했으며 자동 수집 가능성은 재확인하지 않았다. [실거래가 자료제공](https://rt.molit.go.kr/pt/xls/xls.do?mobileAt=v) · [K-apt 관리비 화면](https://www.k-apt.go.kr/apiinfo/goApiInfoSearch.do)

## 허용된 실제 수집 테스트

2026-12-26 KST에 등록된 키로 부천 원미구·광명시의 9월 전월세 및 두 K-apt 단지의 9월 관리비를 제한 조회했다. 개별사용료의 포털 Swagger 경로에 구 버전 이름이 표시되어 HTTP 400이 반환됐고, 같은 공식 명세의 현재 버전 응답 정의에서 확인한 호출로 열 개 항목을 조회했다. 관리비 API의 성공 응답은 단지 기준 항목이다. 결과 차이와 면적별 근거 부족은 비교 JSON에 기록했다. [전월세 API](https://www.data.go.kr/data/15126474/openapi.do) · [개별사용료 API](https://www.data.go.kr/data/15059469/openapi.do) · [진행 기록](PROGRESS.md)

| 체크 | 결과 |
|---|---|
| Windows 기본 샌드박스 HTTPS | Data.go.kr의 robots.txt와 공개 스키마 두 경로에서 연결 직전 `WinError 10013`. HTTP 상태는 수신하지 못했다. 승인된 읽기 전용 Windows 요청에서 포털 연결에 성공했다. |
| LH 공개 메타데이터 | [카탈로그 JSON](https://www.data.go.kr/catalog/15058530/openapi.json) HTTP 200, 1,978 B. 응답은 `text/html` 표기였으나 JSON 파싱에 성공했다. 데이터셋 ID 15058530과 제공기관이 일치했다. |
| HUG 공개 CSV | [포털 공식 다운로드](https://www.data.go.kr/data/15139525/fileData.do)에서 파일 응답 HTTP 200, `application/octet-stream`, 717,472 B. UTF-8로 디코딩하지 못했고 CP949로 성공했다. CSV 헤더 15개, 4,884개 데이터 행 중 열 수 불일치 0개. 바이트 SHA-256 `cb3498f4f5a84c483b3a03a0803436547aa1b156c9b72e22f7c8680a23d2d76d`. 파일명은 2026-09-30 스냅샷이며 개별 주택·공고의 실시간 현황으로 집계하지 않는다. |
| HUG 공개 공고 PDF | [2026-05-29 첨부 PDF](https://www.khug.or.kr/hug/homepage_file_upload/jeonse_notice_260529.pdf) HTTP 200, `application/pdf`, 678,017 B. PyMuPDF로 15페이지와 첫 페이지 텍스트 확인. SHA-256 `d0dbf89501a0e1e1d01261e8df7b584ce37a69cf2ab30611d5607609568b1fef`. |

파일 원본은 테스트에서 메모리로 읽었다. CSV 전수 행의 값 검증, PDF 전체 필드 추출 정확도와 지역별 집계는 이번 테스트 범위 밖이다. 다운로드 버튼의 웹 요청은 파일 수신 경로를 확인하는 데 사용했다. Phase 1의 HUG 수집 방식은 사용자가 받은 공개 파일의 가져오기다.

## 인증키 신청 경로

1. 사용자가 [공공데이터포털 활용 안내](https://www.data.go.kr/ugs/selectPublicDataUseGuideView.do)에 따라 로그인한다.
2. Phase 1 시작 시 [LH](https://www.data.go.kr/data/15058530/openapi.do)와 [마이홈](https://www.data.go.kr/data/15108420/openapi.do)을 각각 활용신청한다. [iH](https://www.data.go.kr/data/15149725/openapi.do)는 출처 표시·비상업 조건으로 신청할 수 있다. 이후 단계에서 청약홈·실거래가·K-apt를 해당 데이터셋별로 신청한다.
3. 마이페이지의 활용신청 현황에서 승인, 발급 형식, 개발계정 호출 한도를 확인한다. 키는 Git 제외 파일 `config/local/apis.ini`의 해당 `service_key`에 입력한다. 기본 공식 주소를 쓰는 경우 기존 환경변수도 사용할 수 있다. [로컬 설정 안내](../README.md#공식-api-시험)
4. 명세가 제공하는 공식 시험 UI 또는 승인된 CLI에서 작은 조회 한 건을 확인한다. 포털 공통 Swagger 예시의 테스트 키는 문서에서 지원하는 서비스에 한해 사용한다.

## Phase 1 LH 실호출

2026-12-08 KST 기준 경기 임대주택(`CNP_CD=41`, `UPP_AIS_TP_CD=06`) 목록에서 인증과 페이지 처리를 확인했다. 포털 표에 나오는 게시일·마감일 이름을 조회 조건으로 보내면 실제 응답은 기본 게시일 범위를 사용했다. 실제로 기간을 제어하는 입력은 `PAN_ST_DT`, `PAN_ED_DT`(`YYYYMMDD`)였고, `dsSch`의 두 필드로 적용 범위를 확인했다. 12월 2~8일 요청은 1페이지에 2건을 반환했다. [실행 기록](PROGRESS.md#2026-12-08-kst--lh-공식-api-실조회)

## Phase 1 마이홈 실호출

2026-12-08 KST 기준 경기 12월 목록의 `totalCount`는 공고 ID 수와 다른 11개 공급 행을 나타냈다. `pblancId`로 묶으면 공고가 3개였다. 한 공고에 여러 공급 행이 포함되며 `houseSn=0`이 반복될 수 있다. 이 경우 원본 행의 내용 해시를 써서 서로 다른 공급 행을 보존한다. 매칭되지 않은 두 관측 사이의 장기 주택 동일성은 미확인으로 둔다.

마이홈의 `pcUrl`은 마이홈 상세 페이지이고 `url`은 공급자 원문 링크다. 이번 표본의 마이홈 공고 3개는 `url`에 포함된 LH 공고 ID와 기관 코드를 고유 조합으로 대조했다. 경기남부 집주인 임대주택은 LH 유형 `13`에서 확인됐다. [실행 기록](PROGRESS.md)

## Phase 1 iH 실호출

2026-12-08 KST 기준 12월 2~8일 조회에서 HTTP 200·업무코드 `200`, 게시물 총 19건을 확인했다. 페이지 크기를 10으로 바꾼 실행은 10건과 9건을 순서대로 반환했다. 게시판 코드와 원문 `msg_seq`를 결합한 식별자로 두 실행의 동일한 19건을 확인했다.

`seNm`과 `tyNm`은 게시물 분류로 보존한다. 표본에서 `임대/일반`은 토지·행사 등도 포함했고, 전세 임차인 모집 접수 사이트 안내가 `분양/주택분양`으로 분류됐다. 공공임대 모집 보고에는 공고 제목·원문으로 게시물의 목적을 확인한 결과를 사용한다. [실행 기록](PROGRESS.md)

## Phase 2 광명도시공사 공개 PDF 표본

2026-12-16 KST에 경기지방중소벤처기업청의 게시글에서 공개한 광명소하 행복주택 PDF를 한 차례 내려받았다. `www.mss.go.kr`의 robots.txt에서 해당 다운로드 경로의 접근 허용을 확인했다. PDF는 1,041,144바이트이며 SHA-256은 `4b0149ea545cd575ca7b0cc9c313ec91dfff427bcc5c4168921682d07c45630a`다. 원문에 표시된 입주자 모집공고일은 2025-12-30이다. [공식 배포 게시글](https://www.mss.go.kr/site/gyeonggi/ex/bbs/View.do?bcIdx=1066446&cbIdx=323) · [공개 PDF](https://www.mss.go.kr/common/board/Download.do?bcIdx=1066446&cbIdx=323&streFileNm=8bf092c9-202a-48a8-a35e-9c0ad20ee87d.pdf) · [robots.txt](https://www.mss.go.kr/robots.txt)

같은 날 청약센터 `house.gmuc.co.kr`의 robots.txt는 HTTP 404였고 공식 모집공고 API는 확인하지 못했다. 공사 본홈페이지의 robots.txt에는 Googlebot의 `/user/board/` 제한이 있었다. 운영에 연결한 경로는 `www.mss.go.kr`의 경기지방중소벤처기업청 주택특별공급 게시판이다. 목록·상세·다운로드가 모두 그 호스트에 있고 robots.txt는 `User-agent: *`, `Allow: /`를 반환했다. 공개 목록의 제목 검색과 재게시 날짜 범위를 사용하고 요청은 한 번에 하나씩 보낸다. 페이지 상한은 설정의 `max_pages`를 따르며, HTTP 실패에는 같은 실행에서 재시도하지 않는다. 이 게시판에 재게시된 공고가 수집 범위다. [광명도시공사 청약센터](https://house.gmuc.co.kr/) · [경기지방중소벤처기업청 공식 목록](https://www.mss.go.kr/site/gyeonggi/ex/bbs/List.do?cbIdx=323)

## 수도권 보완 API 조사 및 연결

| 소스 | 확인한 제공 범위와 적용 |
|---|---|
| 청약홈 | `getPblPvtRentLttotPblancDetail`에서 공공지원 민간임대 공고번호·공고 URL·위치·접수일을 제공한다. 조회한 페이지가 완전한지 확인한 뒤 설정의 시·도와 기간을 로컬에서 적용한다. [API 명세](https://www.data.go.kr/data/15098547/openapi.do) |
| HUG | 든든전세 분기 파일 변환 API가 있다. 기본 작업 주소는 2026-09-30 공개분 4,884행이다. 페이지 응답을 보존하고 완전한 공개분을 기존 HUG 스냅샷으로 저장한다. 동일한 값의 여러 행도 원본 건수를 유지한다. [공개 데이터와 API 명세](https://www.data.go.kr/data/15139525/fileData.do) |
| SH | 공고홍보 연간 파일 변환 API가 있다. 기본 작업 주소는 2026년 상반기까지 완료된 홍보 98행이며, 주거 모집 제목과 공고일을 추린다. 현재 모집과 접수 조건은 SH 원문에서 확인한다. [홍보 이력](https://www.data.go.kr/data/15170548/fileData.do) · [서울 공공임대 원문 목록](https://housing.seoul.go.kr/site/main/sh/publicLease/list?splyCd=10&supplyType=publicLease) |
| GH | 주택유형·임대 유형별 순위기준 등의 공개 자료를 확인했다. 현재 입주자 모집 목록을 갱신하는 기관 전용 공개 API는 확인하지 못했다. 마이홈과 GH 공식 원문을 대조하는 대상이다. [GH 주택유형 자료](https://www.data.go.kr/data/15119422/fileData.do) · [GH 임대주택 공고](https://apply.gh.or.kr/sb/sr/sr7150/selectPbancRentHouseList.do) |
| 서울 청년안심주택 | 서울 데이터 허브의 임대료·공실 정보와 공식 모집 게시판을 확인했다. 입주자 모집 일정 전용 공개 API는 확인하지 못했다. [임대료·공실 자료](https://data.seoul.go.kr/bsp/wgs/dataView/data300View/10065.do) · [서울주거포털](https://housing.seoul.go.kr/site/main/content/sh02_05) |
| 부천시·광명시 및 광명도시공사 | 공공임대 입주자 모집 전용 공개 API는 확인하지 못했다. 부천시청 공지와 광명 공사 원문은 마이홈 및 기존 광명 재게시 경로의 포함 범위를 확인하는 대상이다. [부천시 공공임대 안내](https://www.bucheon.go.kr/site/homepage/menu/viewMenu?menuid=148006005023006) · [광명도시공사 청약센터](https://house.gmuc.co.kr/) |

## 마이홈 공고 누락 대조와 공개 목록 보완

2026-12-16 KST에 마이홈 실행 75~77의 수도권 공고 19건을 2026-11-02~12-16 게시일 기준으로 비교했다. 공식 게시글 ID와 출처 URL을 우선 대조하고, 마이홈에 원문 URL 정보가 부족한 공고는 같은 발행기관·제목·게시일을 확인했다.

| 공식 채널 | 비교와 적용 결과 |
|---|---|
| GH 주택청약·임대센터 | 임대 9건, 매입임대 2건이 마이홈 결과에 없었다. 공개 목록·상세와 CDN 다운로드의 robots.txt 허용을 확인했고, 직렬로 현재 기간의 공개 목록과 확인된 공고문 PDF를 수집한다. 목록 상한은 `max_pages`이고, 첨부 확인 대기는 공식 링크에서 검토한다. [임대 목록](https://apply.gh.or.kr/sb/sr/sr7150/selectPbancRentHouseList.do) · [매입임대 목록](https://apply.gh.or.kr/sb/sr/sr7155/selectPbancRentHouseList.do) · [robots.txt](https://apply.gh.or.kr/robots.txt) |
| SH 서울주거포털 | 모집·지원 공고 5건이 마이홈 결과에 없었다. 별도 호스트의 공식 공개 목록은 robots.txt로 허용된다. 목록의 발표일 열과 청약 마감은 의미가 다르므로 목록 단계에서 마감일을 설정하지 않는다. 서울주거포털은 첨부를 제공하지 않아 SH 원문 링크를 보존한다. [공식 공개 목록](https://housing.seoul.go.kr/site/main/sh/publicLease/list?supplyType=publicLease&cp=1) · [상세 표본](https://housing.seoul.go.kr/site/main/sh/publicLease/view?cp=1&seq=3&supplyType=publicLease) · [robots.txt](https://housing.seoul.go.kr/robots.txt) |
| 서울 청년안심주택 | 홈페이지의 12월 10일 민간임대 추가모집 5건을 확인했다. 마이홈의 공공임대 범위와는 구분한다. 이 호스트의 robots.txt는 직접 확인 시 HTTP 403이었다. [공식 홈페이지](https://soco.seoul.go.kr/youth/main/main.do) · [마이홈 API 범위](https://www.data.go.kr/data/15108420/openapi.do) |
| 부천시 | 기간을 적용한 새소식 제목 검색에서 확인된 GH 청년 매입임대 공고는 11월 27일 GH 원문의 12월 11일 재게시였다. 마이홈에 없던 건은 GH 목록을 통해 확보했다. [부천시 공지](https://www.bucheon.go.kr/site/program/board/basicboard/view?boardtypeid=26736&encid=sUlv8hzpLV45H0EqIapVwg%3D%3D&menuid=148002001001&pagesize=20) · [GH 공고](https://apply.gh.or.kr/sb/sr/sr7155/selectPbancDetailView.do?pbancKndCd=01&pbancNo=855) |
| 광명시 | 고시공고·새소식의 임대주택·행복주택·입주자 모집 제목 검색에서 기간 내 독립 모집공고를 확인하지 못했다. 11월 매입임대 기사에는 다음 해 공급 계획이 담겨 있다. [고시공고 목록](https://www.gm.go.kr/pt/user/nftcBbs/BD_selectNftcBbsList.do?q_nftcBbsCode=1001) · [공급 계획 보도자료](https://www.gm.go.kr/pt/user/bbs/BD_selectBbs.do?q_bbsCode=2606&q_bbscttSn=20261112084303626) |

## 추가 공고 API 후보

2026-12-16 KST 공식 명세 확인. 제공기관 인증이 필요한 API의 실제 응답과 신규 모집공고 포함 여부는 미검증이다.

| 후보 | 수집 범위와 확인할 항목 |
|---|---|
| 클린아이 고시 및 공고안내 | 공공데이터포털 활용신청이 필요한 무료 API다. 시도·연월 기준으로 지방공기업의 공고 기관, 제목, 내용과 첨부 경로 정보를 조회한다. 공시 대상에 부천도시공사와 광명도시공사가 포함된다. 두 기관의 입주자 모집공고가 실제 응답에 들어오는지 원문 게시판과 대조할 가치가 있다. [API 명세](https://www.data.go.kr/data/15061194/openapi.do) · [공시 대상 기관](https://cleaneye.go.kr/siteGuide/pubCompStatus.do) |
| 서울시 고시공고 | 서울시 대표 누리집에서 하루 한 번 갱신된다. 서울시 발행 주거 관련 공고를 보완할 후보이며, 청년안심주택 민간사업자 모집의 포함 여부는 확인되지 않았다. 기존 `OA-2482`의 대체 데이터셋은 `OA-23050`이다. [API 데이터셋](https://data.seoul.go.kr/dataList/OA-23050/S/1/datasetView.do) · [교체 안내](https://data.seoul.go.kr/together/notice/datasetNoticeView.do?bbsCd=10008&ditcCd=&pageIndex=1&seq=044db9474c270e9dd62b97abb55989fb) |
| 지방정부 공공문서 통합정보 | 공공데이터포털 인증키로 지자체 코드와 제목을 조회할 수 있다. 범위는 지자체 보도·홍보자료이며 본문과 첨부 파일명·경로 정보를 제공한다. 부천·광명시 주거지원 사업 탐색에 활용할 후보이며, 두 시의 고시공고 게시판 수록 범위는 확인되지 않았다. [API 명세](https://www.data.go.kr/data/15179326/openapi.do) |
| 온통청년 청년정책 | 주거지원 정책을 찾을 후보이며 온통청년에서 별도 키를 신청한다. 입주자 모집 수집을 보완하는지는 미확인이다. [이용 안내](https://www.youthcenter.go.kr/cmnFooter/openapiIntro/oaiGuide) · [청년정책 API](https://www.youthcenter.go.kr/cmnFooter/openapiIntro/oaiDoc/10001) |

## 수도권 요약 PDF 검증 표본

2026-12-16~17 KST에 공식 재게시처의 `robots.txt`를 확인하고 아래 공고문을 검증용으로 각 1회 받았다. 반복 수집은 설정하지 않았다. 검증 공고는 보고서의 `기간 밖 보관 PDF`에 표시한다.

| 표본 | 경로와 확인 범위 |
|---|---|
| 서울수서 A2BL 행복주택 | 서울지방중소벤처기업청 `www.mss.go.kr`의 `User-agent: *`, `Allow: /`에서 상세와 `/common/board/Download.do` 접근 허용을 확인했다. [공식 배포 게시글](https://www.mss.go.kr/site/seoul/ex/bbs/View.do?bcIdx=1030328&cbIdx=359) · [robots.txt](https://www.mss.go.kr/robots.txt) |
| 인천검단 AA35-2블록 영구임대 정정 | 인천 서해구 `www.seohae.go.kr`의 응답에 Googlebot 계열 제한이 있었으며, 기존 PDIS 수집기에 해당하는 규칙에는 상세와 게시글의 `/open_content/dong/bbs/bbsMsgFileDown.do` 첨부 경로 제한이 없었다. [공식 배포 게시글](https://www.seohae.go.kr/open_content/dong/bbs/bbsMsgDetail.do?bcd=dongnotice&msg_seq=105018) · [robots.txt](https://www.seohae.go.kr/robots.txt) |

인천청년포털은 일반 에이전트의 `down`·`Down` 포함 경로를 제한한다. 마이홈은 `/hws/com/fms/cvplFileDownload.do`를 제한한다. 두 경로에서 파일을 받지 않았다. [인천청년포털 robots.txt](https://youth.incheon.go.kr/robots.txt) · [마이홈 robots.txt](https://www.myhome.go.kr/robots.txt)

## 최근 서울·인천 공고의 PDF 확보 경로 조사

2026-12-17 KST 일일 요약의 최근 서울 16건·인천 10건에는 등록된 PDF가 없었다. 우선 표본의 공식 게시글과 공개 정책을 한 차례 점검했으며 운영 조회나 재시도 스케줄은 등록하지 않았다.

| 우선 표본 | 확인 결과 |
|---|---|
| 서울 영구임대 LH·SH, 11월 19일 | 노원구 재게시 색인에서 두 PDF를 확인했다. 직접 응답에는 공고 본문과 첨부 주소가 없었다. 강남구도 두 PDF를 안내하지만 `/file/*`가 일반 에이전트 제한이다. 구로·관악 재게시에서 확인한 첨부는 HWPX였다. LH 원본의 다운로드 주소 `/lhapply/lhFile.do`도 제한된다. [노원구](https://nowon.kr/www/user/bbs/BD_selectBbs.do?q_bbsCode=1001&q_bbscttSn=20261119141348721&q_estnColumn1=11) · [강남구 수서동](https://www.gangnam.go.kr/center/board/B_000282/1110380/view.do?keyfield=bdm_main_title&mid=MC140301&office=3220065&pgno=3) · [강남구 robots.txt](https://www.gangnam.go.kr/robots.txt) · [LH robots.txt](https://apply.lh.or.kr/robots.txt) |
| 서울 SH 동작구 신혼부부 잔여세대 | 서울주거포털 상세에 2027-01-04 우편접수 소인 기준과 공급대상 안내가 있다. 해당 상세의 안내에 따르면 첨부파일은 SH 사이트에서 제공한다. [서울주거포털 상세](https://housing.seoul.go.kr/site/main/sh/publicLease/view?seq=1) |
| 인천 옹진백령 공공실버·마을정비형, 11월 25일 | LH 원본과 주택관리공단 재게시에서 두 PDF를 확인했다. LH 파일 경로가 제한되고, 주택관리공단의 `www`, `m`, `humphreys` 호스트의 robots.txt 요청은 HTTP 417이었다. [LH 공공실버](https://apply.lh.or.kr/lhapply/apply/wt/wrtanc/selectWrtancInfo.do?aisTpCd=09&ccrCnntSysDsCd=03&mi=1026&panId=2015122300021054&uppAisTpCd=06) · [LH 마을정비형](https://apply.lh.or.kr/lhapply/apply/wt/wrtanc/selectWrtancInfo.do?aisTpCd=09&ccrCnntSysDsCd=03&mi=1026&panId=2015122300021055&uppAisTpCd=06) · [주택관리공단 인천 목록](https://www.kohom.or.kr/branch/330000/BM005.do) |

## SH·LH·iH 데일리 리포트 원문 대조

2026-12-30 KST에 서울주거포털의 공개 목록 1·2쪽과 목록에 직접 연결된 상세 10건을 확인했다. 기존 공개 웹 세션의 robots 검사와 응답 크기 제한을 적용했고 상세는 건당 한 번 조회했다. 상세에서는 첨부를 제공하지 않는다. SH 원문 호스트는 일반 에이전트의 `/upload`와 일부 AI 에이전트의 전체 범위를 제한하므로 파일 자동 조회는 추가하지 않았다. [서울주거포털 공고 목록](https://housing.seoul.go.kr/site/main/sh/publicLease/list) · [서울주거포털 robots.txt](https://housing.seoul.go.kr/robots.txt) · [SH robots.txt](https://www.i-sh.co.kr/robots.txt)

2026-12-30 KST에 LH 하남풍산3단지 원공고와 정정공고의 공개 상세를 각 한 번 확인했다. 접수는 12월 15~16일에 끝났고 정정 대상은 서류제출대상자 발표, 서류접수, 당첨자 발표 일정이다. 정정본 PDF·HWPX는 확인했지만 링크가 제한 경로 `/lhapply/lhFile.do`를 사용해 다운로드하지 않았다. iH 더샵부평 상세와 공개 정책에는 이 환경에서 접근하지 못했다. [LH 정정공고](https://apply.lh.or.kr/lhapply/apply/wt/wrtanc/selectWrtancInfo.do?aisTpCd=07&ccrCnntSysDsCd=03&mi=1026&panId=2015122300021201&uppAisTpCd=06) · [LH robots.txt](https://apply.lh.or.kr/robots.txt) · [iH 더샵부평 공고](https://www.ih.co.kr/main/bbs/bbsMsgDetail.do?msg_seq=203&bcd=sale_lease&cate1=a)

### SH 접수 일정 자동 조회

2026-12-30 KST에 `housing.seoul.go.kr/robots.txt`가 모든 에이전트에 전체 경로를 허용함을 확인했다. 매일 목록과 함께 접수가 끝나지 않은 SH 공고의 상세를 건당 한 번 조회하며 요청 사이에 1초를 쉰다. 목록 HTML은 상세 주소를 주석에 담고 화면에는 SH 원문 링크를 보여준다. 주소의 `seq`는 목록 순번이라 새 글이 올라오면 바뀐다. 주석이 없어지거나 주소 형식이 바뀌면 조회 실패로 알린다. [robots.txt](https://housing.seoul.go.kr/robots.txt)

## 부천 LH 행복주택 정정본

2026-12-17 KST 기준으로 LH 정정공고 `03:2015122300021191`과 마이홈 `21656`에서 같은 정정 내역과 PDF 이름을 확인했다. LH robots.txt는 `/lhapply/lhFile.do`를 모든 에이전트에 대해 제한한다. 바로보기는 HTTP 200을 반환했으며 뷰어에서 원본 저장 기능이 비활성화돼 있다. 마이홈은 이전 확인에서 파일 다운로드 경로를 제한했고, 이번 robots.txt 재확인 요청은 타임아웃이었다. [LH 정정공고](https://apply.lh.or.kr/lhapply/apply/wt/wrtanc/selectWrtancInfo.do?panId=2015122300021191&ccrCnntSysDsCd=03&uppAisTpCd=06&aisTpCd=10&mi=1026) · [LH robots.txt](https://apply.lh.or.kr/robots.txt) · [마이홈 정정공고](https://www.myhome.go.kr/hws/portal/sch/selectRsdtRcritNtcDetailView.do?pblancId=21656&houseSn=2)

공식 상세정보 API 15057999는 공공데이터포털에서 활용신청이 필요하며 문서상 개발 계정 신청 가능 트래픽은 10,000이다. 기존 키로 정정공고 1건만 요청했으며 HTTP 403을 반환했다. 별도로 허용된 파일 URL이나 운영 수집 경로는 확인되지 않았다. [공식 API 명세](https://www.data.go.kr/data/15057999/openapi.do)

공고 본문과 LH 행복주택 입주자격, 표준임대차계약서 및 정부24 전입신고 안내를 확인했다. 이 공고의 미혼 공동거주·두 사람 전입 허용 여부를 확정할 수 있는 공개 근거는 확인되지 않았다. [LH 입주자격](https://apply.lh.or.kr/lhapply/cm/cntnts/cntntsView.do?cntntsId=1201391&mi=1201663) · [표준임대차계약서](https://www.law.go.kr/LSW/flDownload.do?bylClsCd=110202&flSeq=171419403#page=1) · [정부24 전입신고](https://www.gov.kr/mw/AA020InfoCappView.do?CappBizCD=13100000016&Mcode=10201)

## OCR 검증용 공개 스캔 표본

2026-12-25 KST에 서초구 반포2동 통장 모집 공고의 상세 게시글과 PDF 첨부 경로를 `www.seocho.go.kr`의 robots.txt에서 확인했다. 첨부는 검증용으로 한 번 내려받았다. PDF는 743,296바이트, 1쪽, 텍스트 레이어 0자이며 SHA-256은 `9ac6c9b9ca45cc3c7f0c93ec5ca16c50f2ff4bf6a27247af4aef748932464815`다. 로컬 표본은 `data/ocr_review`에 보관한다. 자동 수집 소스에는 연결하지 않았다. [공식 게시글](https://www.seocho.go.kr/site/seocho/ex/bbs/DongView.do?bcIdx=407275&cbIdx=57&dongCode=v7) · [robots.txt](https://www.seocho.go.kr/robots.txt)

2026-12-26 KST에는 한지붕협동조합의 공식 게시글과 이미지 CDN(`cdn.imweb.me`)의 robots.txt를 확인한 뒤, 게시자가 올린 JPG 공고 중 첫 7쪽을 각각 한 번 내려받았다. 게시글과 파일 URL·SHA-256은 `data/ocr_review/hanjibung_seongsan/source.json`에 보관한다. 검증용 표본이며 정기 수집 경로에는 연결하지 않았다. [운영기관 공고](https://www.xn--9r3bn6tz4i.kr/65/?bmode=view&idx=177069912) · [게시글 호스트 robots.txt](https://www.xn--9r3bn6tz4i.kr/robots.txt) · [CDN robots.txt](https://cdn.imweb.me/robots.txt)
