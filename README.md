# Personal Data Intelligence System

개인 PC에서 주거 데이터를 수집하고 원본과 출처를 보존한 뒤 Python으로 검증·평가하는 프로젝트다. **Phase 1**에서 LH·마이홈·iH의 수집, 원본 재생, SQLite 이력과 일일 보고를 검증했다. **Phase 2**에서 PDF 원본 보관, 근거가 연결된 일일 요약과 조회, 스캔본 OCR 값의 원문 대조와 선택 승인을 검증했다.

## 로컬 실행

기존 Python 3.10 이상에서 프로젝트 루트의 스크립트만 실행하면 된다. Linux에서는 `python3`를 사용한다.

```powershell
python run_collection.py
```

[수집 설정](config/collection.ini)에서 다음 세 항목을 주로 변경한다.

| 설정 | 기본값과 의미 |
|---|---|
| `[collection] regions` | `서울, 경기, 인천`. 지정한 시·도 전역의 공고를 조회한다. 한 곳만 조회하려면 예를 들어 `경기`를 입력한다. |
| `[period] mode`, `lookback_days` | `rolling`, `45`. 한국 시간 기준 오늘을 포함한 최근 45일이다. 날짜를 직접 지정하려면 `mode = fixed`로 바꾸고 `start_date`, `end_date`를 입력한다. |
| `[report] priority_cities` | `서울, 경기, 인천`. 왼쪽부터 결과에 먼저 표시한다. `광명시`처럼 시·군·구를 앞에 적으면 그 지역을 따로 모아 먼저 보여준다. 수집 지역은 `regions`가 정한다. |
| `[report] pdf` | `yes`면 일일 요약과 함께 PDF 데일리 리포트를 만든다. |

같은 파일에서 LH 공고 유형, iH 분류와 페이지 한도도 설정할 수 있다. 마이홈은 해당 월의 전체 응답을 DB에 저장하며, 우선 지역 목록에는 지정한 게시일 범위의 공고를 표시한다. 키와 엔드포인트는 기존 `config/local/apis.ini`에서 읽는다.

경기를 조회하면 기본 소스 `gmuc`가 경기지방중소벤처기업청 게시판의 광명도시공사 재게시 PDF를 찾아 같은 실행에서 보관·추출한다. 검색 기간에는 재게시처의 게시일을 사용하고 보관 폴더에는 PDF의 모집공고일을 사용한다. `sources = gmuc`, `regions = 경기`로 이 경로만 조회할 수 있다. 수집 범위는 이 게시판에 재게시된 광명도시공사 입주자 모집공고 첨부이며, 각 실행에서 robots.txt를 확인한다. [공식 게시판](https://www.mss.go.kr/site/gyeonggi/ex/bbs/List.do?cbIdx=323)

기본 소스 `gh`는 경기 선택 시 GH 임대주택·매입임대 목록을 확인하고, `sh_portal`은 서울 선택 시 서울주거포털의 SH 모집 목록을 확인한다. 모집공고와 목록 원본을 저장하고 저장된 마이홈에 대응 항목이 없는 공고를 표시한다. GH는 확인된 공개 공고문 PDF를 보관하고, 서울주거포털은 SH 원문 링크를 제공한다. [GH 공식 목록](https://apply.gh.or.kr/sb/sr/sr7150/selectPbancRentHouseList.do) · [서울주거포털 SH 목록](https://housing.seoul.go.kr/site/main/sh/publicLease/list?supplyType=publicLease)

기본 소스 `applyhome`은 청약홈 공공지원 민간임대 목록을 읽고 설정에 지정된 수도권 지역과 공고일 범위를 적용한다. 기본 실행에는 HUG 든든전세 분기 공개분(`hug_api`)과 SH 공고홍보 연간 공개분(`sh_api`)도 포함된다. HUG 분기 공개분은 원본 행을 빠짐없이 보관하고 SH 공고홍보 공개분은 서울 선택 시 주거 모집 관련 제목을 조회 기간으로 추린다. [청약홈](https://www.data.go.kr/data/15098547/openapi.do) · [HUG 공개분](https://www.data.go.kr/data/15139525/fileData.do) · [SH 공개분](https://www.data.go.kr/data/15170548/fileData.do)

터미널에는 소스별 실행 ID·결과, 저장 위치와 서울·경기·인천 공고 후보가 표시된다. 일부 조회가 실패해도 다른 조회는 진행한다. API 조회 후에는 아래 방법으로 넣어둔 PDF를 한꺼번에 처리한다. 조회 범위만 확인하려면 `python run_collection.py --dry-run`, 다른 설정을 쓰려면 `python run_collection.py --config <path>`를 실행한다. 상대 경로는 프로젝트 루트를 기준으로 해석한다.

## 수도권 공고 일일 요약

기본 실행이 끝나면 `data/reports/YYYY-MM-DD_공고요약.md`를 작성한다. 이미 저장된 자료로 요약만 다시 만들려면 `python run_collection.py --report`를 실행한다. API 키나 네트워크 없이 실행할 수 있다. `[collection] regions`에 지정된 지역의 공고를 `[report] priority_cities` 순서에 따라 시·도별로 보여준다. 요약 JSON의 `cities`에는 공고에서 확인한 시·군·구를 담으며, 확인하지 못하면 비워 둔다. 여러 지역에 걸친 공고는 한 번 표시한다. 게시일 범위 밖의 보관 PDF에는 별도 제목을 붙인다.

`[report] pdf = yes`이면 같은 폴더에 `YYYY-MM-DD_데일리리포트.pdf`도 만든다. 설치된 Edge나 Chrome으로 변환하므로 추가 설치는 필요 없다. 마감되지 않은 공고를 마감이 빠른 순서로 싣고, 직전 요약에 없던 공고와 마감일이 바뀐 공고를 표시한다. 확인하지 못한 값은 `확인 필요`로 남긴다. PDF를 만들지 못해도 요약은 저장되며 종료 코드는 2다.

이 PC에는 Windows 예약 작업 `PDIS 데일리 리포트`가 매일 07:30에 `tools/daily_report.py`를 실행하도록 등록되어 있다. Windows에 로그인되어 있어야 하며, 그 시각을 놓치면 PC를 켜고 로그인한 뒤 실행된다. 실행 기록은 `data/logs/YYYY-MM-DD.log`에 남는다. 잠시 멈추려면 PowerShell에서 `Disable-ScheduledTask -TaskName 'PDIS 데일리 리포트'`를 실행한다.

우선 지역 공고와 별도로 검토한 공고의 요약 JSON에는 입주 예정일, 소득·자산 기준, 혼인 증빙 기한, 미혼 공동거주, 두 사람 전입 여부를 `housing_facts`에 담는다. 원문 대조 결과를 `data/pdf_reviewed_facts.json`에 보관하며 동일한 SHA-256의 PDF에만 적용한다. 근거는 공식 게시글과 PDF 뷰어 기준 쪽수로 확인할 수 있다. 정정 전 자료는 `pre_correction_reference`로 표시한다. `unconfirmed` 항목에 연결된 `pdf_context`는 관련 문구가 있는 쪽을 가리킨다. 새로운 PDF는 대조 기록이 추가될 때까지 해당 필드를 미확인으로 둔다.

공식 웹 게시글의 검토 기록은 `data/official_notice_reviews.json`에 보관한다. 수집처, 공고 ID, 공식 URL이 일치하면 일일 요약 JSON에 `official_notice_review`로 포함한다.

검토 기록의 `application_window`가 같은 공고에 연결되고 공식 상세 HTML의 경로·SHA-256이 맞으면, 확인한 접수 날짜를 요약과 PDF에 반영한다. 현재 PDF에서 확인한 접수 일정이 있으면 그 근거를 유지한다. 데일리 PDF의 ‘일정 근거’는 웹 상세를 열며 PDF 쪽수는 부여하지 않는다. 순위별·조건부 일정이나 날짜가 모순되는 자료에는 공고 전체의 단일 마감일을 입력하지 않는다.

SH 공고는 기본 실행 때 서울주거포털 상세에서 접수 일정을 자동으로 읽는다. 순위마다 접수일이 다르면 PDF에 순위별로 표시한다. 날짜와 요일이 어긋나는 등 일정을 확정할 수 없으면 `확인 필요`로 남긴다. 읽은 결과는 `data/sh_schedules.json`에 있으며, 같은 SH 공고의 수기 검토 일정보다 우선한다. 같은 상세에서 신청 자격, 공급 호수, 접수 방법을 원문 그대로 읽어 요약 JSON의 `notice_details`와 PDF에 표시한다. 상세에 적혀 있지 않으면 비워 둔다.

광명소하 행복주택, GH 소하동 청년 매입임대, 서울수서 A2BL 행복주택, 인천검단 AA35-2 영구임대 정정공고의 `supply_types`에는 신청 유형별 접수 일정, 기본 보증금·월세, 자격 요건을 공식 링크와 PDF 뷰어 쪽수와 함께 담는다. 유형 연결 기록은 `data/pdf_reviewed_supply_types.json`에 보관한다. 현재 공고의 공식 URL과 PDF SHA-256이 모두 일치할 때 적용한다. 계약 때 안내되는 금액은 `unconfirmed`로 표시하고, 공고에 있는 산정 기준은 `rent.rule`에서 확인할 수 있다.

### 공급유형 조회

```powershell
python run_collection.py --query 광명 청년 --rank 2 --from 2026-12-10 --to 2026-12-11
```

최신 일일 요약을 읽고 일치하는 공급유형을 JSON으로 터미널에 출력한다. `--summary`에 이전 요약 경로를 지정할 수 있다. `--rank`를 생략하면 순위 조건 없이 조회한다. `--from`, `--to`는 양 끝 날짜를 포함하며 신청 가능 기간과 겹치는 유형을 조회한다. 날짜 조건을 생략하면 해당 요약에 포함된 모든 접수 기간이 대상이다. 기간이 겹치는지 확인할 수 없는 후보는 `unconfirmed_dates`에 표시하며 임대료와 자격 항목의 미확인 상태 및 원문 근거를 그대로 전달한다. 요약 JSON에 공급유형이 구조화된 공고를 조회한다.

같은 이름의 `.json` 파일에 공고와 공급 조건을 저장한다. 금액은 원 단위 정수이며, 미확인 값은 `null`과 확인 상태로 표현한다. `pre_correction_pdfs`는 정정 전 참고 자료, `unconfirmed_version_pdfs`는 버전 확인이 필요한 자료다. PDF 경로는 보고서 폴더 기준 상대 경로이고 `pdf_page`는 PDF 뷰어 기준 쪽수다. `priority_week`는 한국 시간 기준 월~일에 접수 일정이 겹치는 우선 지역 공고와 일정 확인이 필요한 공고의 공식 링크를 제공한다.

마감일, 기본 보증금·월세, 공급대상과 공식 게시글을 표시한다. PDF 추출값 옆에는 PDF 뷰어에서 해당 쪽을 여는 링크를 붙인다. 정정 전 PDF는 정정본 확보 전까지 참고 자료로 표시한다. 로컬에 PDF가 없으면 API 날짜와 제공된 임대조건을 출처 링크와 함께 표시하고 나머지 항목은 확인 대상으로 남긴다.

### 로컬 LLM 입력 준비

```powershell
python run_collection.py --llm-context 광명 청년 --rank 2 --from 2026-12-10 --to 2026-12-11
```

`--llm-context`는 `--query`와 같은 필터와 요약을 사용해 공급유형별 LLM 입력 JSON을 출력한다. 인용 ID는 해당 출력 안에서 접수 일정, 임대조건, 자격 기준을 공식 링크와 PDF 뷰어 쪽수에 연결한다. 일정 미확인 후보는 따로 표시하고, 미확인·정정 전·버전 미확인 값은 `null`로 전달한다. 자격 항목의 적용 대상(`scope`)과 조건·예외 메모(`note`)를 함께 담고, 전달하지 못한 값의 메모는 뺀다. `application_status`는 요약 기준일(`summary_date`)의 날짜로 계산한 접수 상태다. `upcoming`, `open`, `closes_on_summary_date`, `closed`, `unconfirmed` 중 하나이며 날짜 조건 없이 조회하면 `date_match`는 `no_date_filter`다. JSON에 로컬 파일 경로를 담지 않는다. 이 명령은 기존 요약을 읽는 오프라인 단계이며 모델 호출은 별도 연동이 필요하다.

### 모델 응답 검증

```powershell
python run_collection.py --check-llm-response data/tmp/context.json data/tmp/response.json
```

첫 파일은 `--llm-context`의 출력이고, 둘째 파일은 그 안의 `response_format`에 맞춘 모델 응답이다. 문장마다 공급유형 하나(`group_id`), 확정 여부(`state`), 문장(`text`), 인용 ID(`citations`)를 적는다. 다음 문제가 하나라도 있으면 `rejected`와 종료 코드 1을 반환하고 `errors`에 문장 번호와 이유를 표시한다.

- 인용이 없거나 입력에 없는 인용을 썼다.
- 한 문장에 다른 공급유형을 섞었다.
- 미확인 항목을 확정했거나, 미확인 문장에 미확인이라고 쓰지 않았다.
- 인용한 항목에 없는 숫자를 썼다. `1억 5,000만 원`과 `150,000,000원`은 같은 값으로 읽는다.
- 접수 중이 아닌 공고를 접수 중이라고 했거나, 자격 충족·적합 여부를 판정했다.

통과한 문장에는 공식 링크와 PDF 쪽수를 붙인다. 이 검사는 문장의 뜻까지 확인하지 않는다. 보증금과 월세를 서로 바꿔 쓴 것처럼 같은 인용 안의 값을 잘못 설명한 문장은 통과할 수 있으므로 `review`는 항상 `needs_human_review`다.

### 데일리 리포트 해설

```powershell
python run_collection.py --report-context
python run_collection.py --report
```

첫 명령은 최신 요약에서 마감되지 않은 공고 전체를 모아 `data/reports/날짜_해설입력.json`을 만든다. 모델이 쓴 응답을 같은 폴더의 `날짜_해설응답.json`으로 저장하고 둘째 명령을 실행하면 PDF에 `먼저 볼 공고`와 `공고별 해설`이 들어간다. 이 프로그램은 모델을 호출하지 않는다.

- PDF에서 확인한 값은 `verified_in_pdf`, 공식 API나 공식 상세에 적힌 값은 `stated_in_source`다. 나머지는 `null`과 `unconfirmed`로 전달한다.
- 응답은 위의 모델 응답 검증을 그대로 거친다. 한 문장이라도 어긋나거나 `context_id`가 현재 자료와 다르면 해설 전체를 빼고 PDF에 이유를 표시한다. 표와 나머지 내용은 그대로 나온다.
- 해설 입력에는 공고 내용만 있고 개인 조건과 로컬 파일 경로는 없다.

## 공고문 PDF 보관과 추출

받은 PDF를 모두 `data/inbox`에 넣고 프로젝트 폴더에서 `python run_collection.py`를 실행한다. **PDF만 처리**하려면 `python run_collection.py --inbox`를 실행한다. 이 모드는 API 호출 없이 기존 DB에서 공고를 찾는다. PDF를 가져올 폴더는 [수집 설정](config/collection.ini)의 `[paths] inbox_dir`로 바꿀 수 있다.

파일명과 첫 페이지의 제목·게시일을 저장된 공고와 비교한다. 한 공고를 찾으면 자동으로 연결하고 보관하며, 이미 처리한 파일은 재사용한다. 공고를 특정하기 어려운 파일은 `확인 대기` 사유와 함께 표시한다. inbox에 넣은 파일은 그대로 유지한다. 새 PDF를 읽고 추출하려면 PyMuPDF가 필요하다.

### 확인 대기 PDF 등록

텍스트 레이어가 없는 PDF는 한국어 OCR 후보와 원본 쪽수를 안내하고 확인 대기로 남긴다. Windows의 한국어 OCR 기능을 사용하며, 후보와 화면상 좌표는 `data/ocr_pending/<PDF SHA-256>.json`에서 확인할 수 있다. 원문 대조 전에는 OCR 후보를 SQLite에 기록하거나 일일 요약에 확정값으로 넣지 않는다. Windows 한국어 OCR을 사용할 수 없는 환경에서도 스캔본은 사유를 표시하며 확인 대기로 남는다.

스캔본을 승인하려면 터미널에서 `python run_collection.py --inbox`를 실행한다. 표시된 PDF 쪽에서 OCR 후보를 대조한 뒤 `y`를 누르고 공고 전체 마감일, 보증금, 월세 중 확인한 값과 쪽수만 입력한다. Enter로 빈 항목을 건너뛸 수 있다. 임대조건은 한 번에 한 주택형·호실씩 입력하며, 단지명과 공급대상도 확인한 경우 함께 적는다. 다른 행을 추가할 때는 같은 명령을 다시 실행한다. 저장 전에 연결할 공고와 입력값을 확인하고 `y`를 누른다.

`python run_collection.py --report`로 요약을 갱신한다. 스캔본에서 승인한 값은 요약 JSON에 `reviewed_ocr` 근거로 들어가며 공식 게시글 주소와 PDF 쪽수를 함께 확인할 수 있다. 건너뛴 값과 쪽수는 미확인으로 남는다. 승인 내용은 `data/ocr_approved`에 원본별로 저장한다.

터미널에서 `python run_collection.py --inbox`를 실행한다. 등록 여부를 묻는 텍스트 PDF에 `y`를 입력하면 독립 공고문으로 등록할 수 있다. 공식 공고를 보고 공고명, 기관, 지역, 게시일을 입력한다. 공식 게시글 주소도 함께 보관할 수 있다. 대괄호에 표시된 값은 Enter로 사용하고, 등록 여부를 묻는 첫 질문에서 Enter를 누르면 해당 파일을 건너뛴다.

등록된 PDF는 파일명이 달라져도 내용이 같으면 기존 보관본을 재사용한다. 기본 수집과 입력을 받지 않는 실행에서는 확인 대기 사유를 표시하고 다음 파일로 넘어간다.

원본은 `data/공고문/시도/시군구/연도/월/공고명/01_원본`, 검토 요약과 JSON은 같은 공고 폴더의 `02_추출`에 저장한다. 같은 바이트는 SHA-256으로 재사용하고 서로 다른 내용은 각각 보관한다. 검토 요약에서는 PDF 쪽 번호를 따라 원문을 대조할 수 있다.

### 공고를 직접 지정하거나 웹에서 받기

확인 대기 파일은 공고 ID와 지역을 직접 지정할 수 있다. 웹 모드는 게시글과 파일 호스트의 robots.txt를 확인하고 공개 직접 링크에서 PDF를 가져온다. [GH 안양냉천 공고](https://apply.gh.or.kr/sb/sr/sr7150/selectPbancDetailView.do?pbancKndCd=01&pbancNo=844)

```powershell
python run_collection.py --pdf 'data/inbox/붙임_부천시행복주택예비자모집공고(20261207).pdf' --notice-id '03:2015122300021172' --city 부천시
python run_collection.py --web-pdf 'https://apply.gh.or.kr/sb/sr/sr7150/selectPbancDetailView.do?pbancKndCd=01&pbancNo=844' --source gh --region 경기도 --city 안양시 --posted 2026-11-25 --title '안양냉천 경기행복주택 입주자 모집 공고'
```

## 부천·광명 주거비 표본 비교

보관된 국토부 전월세 CSV와 K-apt의 원본 CSV·화면 검토값으로 2026년 8~10월 표본을 재현한다.

```powershell
python run_collection.py --compare-costs data/market_samples/2026-08_to_10/sample.json
```

결과는 같은 폴더의 `comparison.json`에 저장된다. 검토된 단지명, 법정동·지번·연도로 단지를 특정하고 계약월과 같은 발생월의 동일 전용면적 관리비만 연결한다. 보증금은 별도 기록하고, 월세와 K-apt 관리비 참고값이 모두 확인되면 `monthly_cost.rent_plus_management_krw`에 합계를 저장한다. 합계는 공용관리비·개별사용료·장기수선충당금 월부과액이 포함된 K-apt 공시값을 사용한다. 세대 실제 부과액, 월세 또는 관리비 근거가 부족한 월 합계는 미확인으로 남긴다.

표본 목록에 매매 CSV가 있으면 계약일까지 최근 6개월의 동일 단지·전용면적 중개거래를 대조한다. 과거 CSV를 `sale_history_exports`로 추가하면 6개월 비교 표본이 2건 미만인 거래에 한해 12개월까지 확인한다. 해제 신고가 표시된 거래를 제외하고 개인 간 중개거래에서 구분 가능한 표본이 2건 이상일 때 최소 매매가 대비 보증금 비율을 참고값으로 기록한다. 보증금 안전성 판단의 별도 근거는 미확인으로 남는다.

매매 CSV는 면적과 금액을 `전체`로 조회한 원본을 그대로 넣는다. 파일 상단의 지역과 계약일자가 비교 기간 전체를 덮지 않으면 6개월 비교는 `sale_period_unconfirmed`로 남고, 12개월 확대는 적용하지 않는다. 표본 목록에 입력한 관리비는 K-apt CSV의 ㎡당 금액×전용면적(차이 1원 미만) 및 구성 합계와 대조한다. 다르면 오류를 표시하고 이전 결과를 유지한다. K-apt CSV에는 발생월이 없으므로 `management_month`는 화면에서 직접 확인한다.

### 비교용 API 이용 신청

공공데이터포털에서 아래 서비스별로 활용신청하고, 승인된 일반 인증키를 `config/local/apis.ini`의 해당 `service_key`에 넣는다. 포털에 같은 인증키가 표시되면 승인된 섹션에 같은 값을 사용한다. 이 설정은 부천·광명 표본 API 대조 준비용이다.

| 용도 | 공공데이터포털 데이터셋 | 설정 섹션 |
|---|---|---|
| 아파트 보증금·월세 | [아파트 전월세 실거래가 자료 15126474](https://www.data.go.kr/data/15126474/openapi.do) | `[molit_rent]` |
| K-apt 단지코드 | [공동주택 단지 목록제공 서비스 15057332](https://www.data.go.kr/data/15057332/openapi.do) | `[kapt_list]` |
| 단지 주소·전용면적 정보 | [공동주택 기본 정보제공 서비스 15058453](https://www.data.go.kr/data/15058453/openapi.do) | `[kapt_basic]` |
| 공용관리비 | [공동주택관리비 공용관리비 15057937](https://www.data.go.kr/data/15057937/openapi.do) | `[kapt_common]` |
| 개별사용료 | [공동주택관리비 개별사용료 15059469](https://www.data.go.kr/data/15059469/openapi.do) | `[kapt_usage]` |
| 장기수선충당금 월부과액 | [공동주택관리비 장기수선충당금 15059160](https://www.data.go.kr/data/15059160/openapi.do) | `[kapt_reserve]` |

관리비는 먼저 같은 단지·같은 발생월의 구성 항목과 단지 총액을 대조한다. 세대별 부과액과 API가 같은 기준으로 제공하지 않는 면적별 값은 미확인으로 둔다.

## 부천·광명 수기 매물 등록

아래 열을 가진 CSV(UTF-8 또는 Excel 기본 형식 CP949)를 `data/inbox/listings.csv` 같은 로컬 경로에 저장한다. 다음 예는 입력 형식 설명용이다.

```csv
listing_id,district,complex_name,lot,build_year,exclusive_area_m2,deposit_krw,monthly_rent_krw,posted_on,checked_on,source_url
example-01,경기도 부천시 원미구 예시동,예시아파트,123-1,2015,59.98,200000000,1000000,2026-09-10,2026-09-12,https://example.test/list/1
```

매물을 다시 확인할 때 같은 `listing_id`를 쓴다. 같은 내용의 재등록은 건너뛰며, 확인일이 가장 최근인 내용을 조회한다. 같은 확인일에 정정 내용을 넣으면 마지막 등록을 표시하고 등록 결과의 `corrected`에 알린다. 미래 확인일이나, 한 파일에서 ID와 확인일이 같은데 내용이 다른 행은 거부한다. `listing_id`, `district`, `complex_name`, `checked_on`은 필수다. 모르는 값은 비워 두며 명시한 0원은 그대로 보존한다. 원문 링크는 출처로 저장한다.

```powershell
python run_collection.py --import-listings data/inbox/listings.csv
python run_collection.py --listings --listing-city 부천
python run_collection.py --listings --market-sample data/market_samples/2026-08_to_10/listing-references.json
python run_collection.py --cancel-listing example-01 2026-09-12
python run_collection.py --restore-listing example-01 2026-09-12
```

`--cancel-listing`은 확인일을 잘못 넣은 기록을 조회에서 제외한다. 원본과 기록은 남고, 같은 ID의 이전 기록이 있으면 그 기록이 다시 표시된다. 취소된 내용과 같은 행을 다시 가져와도 취소 상태가 유지되며, 건너뛴 행은 등록 결과의 `skipped_cancelled`에 표시한다. `--restore-listing`은 그 확인일의 취소를 모두 되돌리고 마지막 등록 내용을 `current`에 보여준다. 마지막 내용이 오타였다면 복원한 뒤 올바른 CSV를 다시 등록한다. 확인일이 같더라도 값이 달라진 정정 행은 등록할 수 있다.

`--listing-city`를 생략하면 부천·광명을 함께 조회한다. 래미안부천중동·광명역푸르지오의 보관 표본을 연결한 `listing-references.json`은 이 PC의 로컬 자료에 있다. 매물 확인일 기준으로 동일 단지·전용면적의 과거 90일 전월세 거래와 관리비 참고값을 연결한다. 관리비는 매물 확인일까지 공개된 것이 확인된 자료 중 같은 단지·전용면적의 가장 최근 발생월 값을 쓴다. 확인월부터 3개월 전까지 살펴보며, 적용 가능한 근거가 없으면 관리비와 월 합계가 미확인으로 남는다. 사용한 달은 `monthly_cost.management_month`, 공개 근거는 `management_fee.reference.publication`에 표시한다. `basis`가 `published_on`이면 K-apt 공개일, `observed_on`이면 자료를 받아 확인한 날이다. 공개일을 모르는 관리비는 확인한 날 이후의 매물에만 쓴다. 확인한 날은 아래 검토 JSON에서만 읽으며 표본 목록의 `reviewed_on`은 근거로 쓰지 않는다. 공개 근거를 추가하려면 표본 목록의 해당 관리비 항목에 검토 JSON 경로와 해시를 `publication_review.file`과 `publication_review.sha256`으로 등록한다. 검토 JSON의 `complex`에는 단지명(`name`)과 주소(`legal_address`), `web_publication`에는 발생월(`occurrence_month`), 공개일(`published_on`), 공식 K-apt 링크(`official_url`)를 기록한다. 공개일을 모르면 `web_publication` 대신 자료를 실제로 확인한 날(`observed_on_kst`)과 `months` 목록을 적는다. `months`의 각 항목에는 발생월(`occurrence_month`)과 그 달 관리비 CSV의 해시(`web.evidence.sha256`)를 적으며, 표본 목록의 `kapt_csv.sha256`과 같아야 인정한다. 등록한 근거 파일이 없거나 해시가 다르면 오류로 중단한다. 전월세의 `period.fully_searched`가 `false`이면 90일 중 자료가 없는 기간이 있다. 전 기간을 조회했고 거래가 없으면 `no_transactions`다. 매매 참고값에는 매매 CSV를 받을 때 실제로 선택한 단지의 범위를 표본 목록에 보존해야 한다. 해당 매매 항목의 `complex_scope`에 `complex_name`, `legal_district`, `lot`, `build_year`를 적는다. 검증 자료가 부족하면 미확인으로 표시한다.

`conditions`에는 전용면적 33.06㎡ 초과, 보증금 2억 원 이하, 매매가 대비 보증금 등급(65% 이하 최우선, 70% 이하 우선 검토, 75% 이하 주의, 초과 비추천)을 표시한다. 면적이나 보증금이 기준을 벗어나면 `부적합`이다. 역 도보, 주차, 권리관계, 반환보증은 확인하지 않으므로 기준을 충족해도 `미확인`으로 둔다. 조건에 맞지 않는 매물도 저장과 조회에서 제외하지 않는다.

## 개별 명령

HUG 공개 파일 가져오기, 저장된 파일 재생, 특정 날짜 전체 실행 조회는 기존 개별 명령을 사용한다.

```powershell
$env:PYTHONPATH = "src"
python -m pdis import --source hug --file data/inbox/hug_20260930.csv
python -m pdis replay --run 1
python -m pdis report --date 2026-12-07
python -m unittest discover -s tests -v
```

클린 체크아웃에서 실행할 때는 [공식 HUG 파일](https://www.data.go.kr/data/15139525/fileData.do)을 직접 내려받고 `--file`에 실제 경로를 넣는다. `replay`에는 가져오기 결과에 표시된 `id`를 넣는다. Linux에서는 `export PYTHONPATH=src` 이후 같은 명령을 `python3`로 실행한다. `--data-dir`를 명령 앞에 지정하면 별도 저장소를 사용할 수 있다.

## 공식 API 시험

청약홈·HUG·SH는 공공데이터포털에서 해당 서비스의 활용신청을 한 뒤 `config/local/apis.ini`의 `[applyhome]`, `[hug_api]`, `[sh_api]`에 승인된 `service_key`를 입력한다. 키가 비어 있으면 해당 소스에는 `인증 대기`가 표시된다. HUG와 SH의 기본 주소는 현재 확인한 공개분을 가리키며, 새 공개분을 가져올 때는 해당 데이터 명세의 HTTPS 작업 주소로 업데이트한다.

프로젝트 루트 기준 `config/local/apis.ini`에 `[lh]`, `[myhome]`, `[ih]` 섹션이 있다. 공식 `endpoint`는 기본값으로 채워져 있다. 승인된 API의 `service_key =` 뒤에 발급값을 따옴표 없이 입력한다. 포털의 Decoding 키와 URL 인코딩 키를 둘 다 사용할 수 있다. 엔드포인트를 수정할 때는 인증키와 쿼리가 없는 HTTPS 호출 주소를 입력한다.

설정 파일은 Git에서 제외한다. 새 체크아웃에는 [예제 설정](config/apis.example.ini)을 `config/local/apis.ini`로 복사한다. 다른 파일을 쓰려면 `collect --api-config <path>`를 지정한다. 기본 공식 주소를 사용하는 경우 키 칸이 비어 있으면 기존 환경변수(`PDIS_LH_SERVICE_KEY`, `PDIS_MYHOME_SERVICE_KEY`, `PDIS_IH_SERVICE_KEY`)도 지원한다. 엔드포인트를 바꾸면 해당 섹션에 키를 함께 넣는다. [API 신청 경로](docs/DATA_SOURCES.md#인증키-신청-경로)

```powershell
python -m pdis collect --source lh --start 2026-12-01 --end 2026-12-07 --region 41 --type 06
python -m pdis collect --source myhome --start 2026-12-01 --end 2026-12-31 --region 28
python -m pdis collect --source ih --start 2026-12-01 --end 2026-12-07
```

마이홈은 일자 입력을 해당 월 범위로 변환한다. LH는 게시일 범위를 `PAN_ST_DT`와 `PAN_ED_DT`로 전달하고 응답에서 적용 범위를 확인한다. iH는 분양을 포함한 게시분류를 보존한다. 기본 조회는 페이지당 10건, 최대 10페이지다. `--page-size`와 `--max-pages`를 승인 한도와 조회 범위에 맞춰 조정한다. 페이지 예산에 도달한 실행은 부분 실패로 남고 기존 공고 버전을 갱신하지 않는다. 종료 코드는 정상/정상 0건 `0`, 실패 `1`, 부분 `2`, 키보드 중단 `130`이다.

## 확인 결과

- PC 환경과 점검 범위는 [진행 기록](docs/PROGRESS.md)에 정리했다.
- [데이터 소스 조사](docs/DATA_SOURCES.md)에 공공임대 8곳, 민간 플랫폼 6곳, 실거래가와 K-apt의 접근 근거, 수집 경로 및 실측을 기록했다.
- [Phase 1 진행 조건](docs/ROADMAP.md)과 [실행 기록](docs/PROGRESS.md)에 검증 범위와 인수 대기 항목을 기록했다.

## 설계 문서

- [요구사항](docs/SRS.md)
- [아키텍처와 디렉터리](docs/ARCHITECTURE.md)
- [데이터베이스 스키마](docs/DATABASE_SCHEMA.md)
- [테스트 계획](docs/TEST_PLAN.md)
- [기술 의사결정](docs/DECISIONS.md)
- [미해결 항목](docs/KNOWN_ISSUES.md)
- [작업 지침](AGENTS.md)
