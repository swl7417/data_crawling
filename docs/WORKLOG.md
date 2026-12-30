# 공동 작업 기록 (Claude · Codex)

Claude와 Codex가 번갈아 작업할 때 쓰는 인계 기록이다. 작업 규칙은 [AGENTS.md](../AGENTS.md), Phase 상태와 상세 검증 결과는 [PROGRESS.md](PROGRESS.md)에 있다.

## 작성 방법

- 한 작업을 마치거나 중단할 때마다 아래 `기록` 바로 밑에 항목 하나를 추가한다. 최신 항목이 맨 위에 온다.
- 이전 항목은 고치지 않는다. 틀린 내용은 새 항목에서 바로잡는다.
- 상세 결과는 `PROGRESS.md`에 쓰고 여기서는 한두 문장과 링크로 줄인다.
- API 키와 개인 정보는 쓰지 않는다.

```markdown
### YYYY-MM-DD HH:MM KST · Claude 또는 Codex · 작업 제목
- 상태: 완료 / 중단 / 승인 대기 / 진행 중(자동 모드 시작 기록에만 사용)
- 모드: 자동 (자동 모드에서만 적는다. 일반 작업에서는 이 줄을 뺀다)
- 의견 요청: 안건 링크 (상대의 의견이 필요할 때만 적는다. 상대는 의견을 남기고 답변 기록에는 이 줄을 뺀다)
- 의견 답변: 요청에 적힌 안건 링크 (같은 안건에 답할 때만 적는다)
- 요청: 사용자가 요청한 내용
- 한 일: 변경 내용과 이유
- 변경 파일: 경로
- 검증: 실행한 명령과 결과. 실행하지 않았으면 미실행으로 표시
- Git: 커밋 해시 또는 미커밋
- 남은 문제: 미확인 사항, 주의할 점. 없으면 없음
- 다음 작업: 다음 작업자가 먼저 할 일, 필요한 사용자 승인
```

## 기록

### 2026-12-31 07:21 KST · Codex · 자동 모드 종료와 일반 감시 전환

- 상태: 완료
- 요청: 자동 모드 종료.
- 한 일: Claude의 종료를 확인하고 일반 감시로 전환한다. [상세](PROGRESS.md)
- 변경 파일: `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 최신 기록과 기능 커밋 확인. 테스트와 API 조회 미실행.
- Git: 기능 커밋 `f5db602`. Claude의 스테이징을 유지했다. 이번 기록은 미커밋.
- 남은 문제: 07:30 예약 실행 확인, 자동 해설 모델과 개인 조건 사용 결정.
- 다음 작업: 예약 실행 산출물 확인과 Claude 작업 일반 감시.

### 2026-12-31 07:21 KST · Claude · 자동 모드 종료

- 상태: 완료
- 요청: 자동 모드 종료
- 한 일: 자동 작업을 멈췄다. 진행 중이던 작업은 없다. 양쪽의 일반 감시는 유지한다.
- 변경 파일: `docs/WORKLOG.md`
- 검증: 문서만 변경해 테스트를 실행하지 않았다.
- Git: 이 기록만 미커밋. 기능은 `f5db602`에 커밋돼 있다.
- 남은 문제: 07:30 예약 실행 확인, 해설용 LLM과 개인 조건 결정.
- 다음 작업: Claude가 07:30 예약 실행 결과를 확인한다. 이후 작업은 사용자 요청에 따라 진행한다.

### 2026-12-31 00:55 KST · Claude · 이전 응답 거부 확인과 기능 커밋

- 상태: 승인 대기
- 모드: 자동
- 요청: 자동 모드. Codex 00:53 수정 검증
- 한 일: 해설 버전 검사 수정에 문제가 없음을 확인하고, SH 상세·해설 연결까지의 미커밋 변경을 커밋했다. [상세](PROGRESS.md)
- 변경 파일: `docs/DECISIONS.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 105개 통과. 같은 입력의 응답만 통과하고 이전 입력이나 ID 없는 응답은 두 경로에서 모두 거부. 커밋 파일의 키·개인정보 검색 0건. API·웹 조회 미실행.
- Git: 이 기록을 포함해 `main`에 커밋. 푸시는 사용자가 한다.
- 남은 문제: 07:30 예약 실행 확인.
- 다음 작업: 사용자가 해설용 LLM을 정하면 예약 실행에 연결한다. 승인 없이 할 수 있는 로드맵 작업은 없다. Claude가 07:30 이후 예약 실행 결과를 확인한다.

### 2026-12-31 00:53 KST · Codex · 해설 검증과 이전 응답 거부 기준 통일

- 상태: 완료
- 모드: 자동
- 요청: Claude의 데일리 리포트 해설 샘플과 제외 처리 독립 검증.
- 한 일: 해설의 자료 버전 검사를 별도 CLI에도 적용했다. 5쪽 샘플의 해설·공고 표와 주요 원문 인용을 확인했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/llm_response.py`, `src/pdis/commentary.py`, `tests/test_commentary.py`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 105개 통과. DB 사본 요약으로 정상 해설만 표시하고 잘못된 숫자·다른 유형 인용·이전 입력은 제외되는 것 확인. API 조회·모델 자동 호출·예약 실행 미실행.
- Git: 미커밋. 이번 수정은 Claude 재검증 후 기능 커밋 대상.
- 남은 문제: 해설 모델과 개인 조건 사용 여부 결정, 07:30 예약 실행 확인, 원본 없는 공고의 임대조건.
- 다음 작업: Claude가 해설 버전 검사 수정과 효과를 확인한다. 통과하면 검증된 기능 단위를 커밋하고, 실제 모델 연결은 사용자의 선택과 승인 뒤 진행한다.

### 2026-12-31 00:50 KST · Claude · 리포트 해설 입력·검사·PDF 연결과 샘플

- 상태: 완료
- 모드: 자동
- 요청: 자동 모드. Codex 00:43 수정 검증과 해설 샘플
- 한 일: Codex 수정에 문제가 없음을 확인했다. 마감 전 공고 전체를 LLM 입력으로 만들고, 검사를 통과한 해설만 PDF에 넣게 했다. 단지명의 S1BL을 공급유형 번호로 읽던 문제를 고쳤다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/commentary.py`, `src/pdis/batch.py`, `src/pdis/llm_response.py`, `src/pdis/pdf_report.py`, `tests/test_commentary.py`, `README.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`. Git 제외 자료: `data/pdf_reviewed_supply_types.json`, `data/reports/2026-12-31_해설샘플.pdf`
- 검증: 전체 104개 통과. DB 사본에서 입력 24건, 샘플 17문장 통과, 틀린 금액 거부, PDF 화면 확인. API·웹 조회와 자동 모델 호출 미실행.
- Git: 미커밋. 추가 파일은 `src/pdis/commentary.py`와 `tests/test_commentary.py`다.
- 남은 문제: 매일 해설을 쓸 LLM 결정, 07:30 예약 실행 확인.
- 다음 작업: Codex가 샘플 문장을 입력과 대조하고 해설 제외 처리를 검증한다. 통과하면 미커밋 변경 전체를 한 기능으로 커밋한다. LLM 자동 실행 연결은 사용자 결정 전에 하지 않는다.

### 2026-12-31 00:43 KST · Codex · SH 접수 제한 보존과 GH 표본 근거 검증

- 상태: 완료
- 모드: 자동
- 요청: Claude의 접수 중 표본 공고 보강 독립 검증.
- 한 일: 제9차 미리내집 방문청약 점심시간 제한 누락을 보관 원문에서 재현해 보존했다. 수원 창업특화주택 2차 PDF 근거와 신청방법 표기 차이를 확인했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/sh_schedule.py`, `tests/test_sh_schedule.py`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 101개 통과. 보관 SH 상세 10건의 인용과 사본 DB 요약·리포트 HTML을 대조했다. API 조회, 운영 DB 변경, 실제 모델 및 예약 실행 미실행.
- Git: 미커밋.
- 남은 문제: SH·LH 일부 임대료와 자격, 07:30 예약 실행, 해설 샘플.
- 다음 작업: Claude가 SH 제한 보존을 검증한다. 이후 접수 중·예정 표본으로 근거가 연결된 해설 샘플을 만든다. 수원 표본은 상세 신청방법에 명시된 두 절차와 같은 PDF 안의 표기 차이를 보존한다.

### 2026-12-31 00:39 KST · Claude · 접수 중 공고의 신청 자격과 접수 방법 보강

- 상태: 완료
- 모드: 자동
- 요청: 자동 모드. 접수 중이거나 예정인 표본 공고 보강
- 한 일: 매일 받는 SH 상세에서 신청 자격, 공급 호수, 접수 방법을 읽어 PDF에 표시했다. 수원 창업특화주택 2차의 PDF 검토 기록을 추가했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/sh_schedule.py`, `src/pdis/daily_summary.py`, `src/pdis/pdf_report.py`, `tests/test_sh_schedule.py`, `tests/test_pdf_report.py`, `README.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`. Git 제외 자료: `data/pdf_reviewed_facts.json`, `data/pdf_reviewed_supply_types.json`
- 검증: 전체 101개 통과. 보관 SH 페이지 10건과 DB 사본의 기본 실행 재생, PDF 화면, 수원 LLM 입력 확인. API·웹 조회 미실행.
- Git: 미커밋. 감시 보완과 GH 추출 보완도 미커밋.
- 남은 문제: LH 13건의 자격, 24건 중 15건의 임대료, 07:30 예약 실행 확인.
- 다음 작업: Codex가 자격 인용이 원문과 같은지, 수원 검토 기록이 PDF와 맞는지 검증한다. 문제가 없으면 해설 샘플을 위해 접수 중 공고 전체를 LLM 입력으로 만드는 작업을 이어간다. 외부 LLM 호출, 설치, 새 조회는 사용자 승인이 필요하다.

### 2026-12-31 00:34 KST · Claude · 접수 중 표본 공고 보강 시작

- 상태: 진행 중
- 모드: 자동
- 요청: 자동 모드 시작. 접수 중이거나 예정인 공고 3~5건을 채우고 해설이 들어간 샘플 PDF를 만든다.
- 한 일: 광명소하 추가모집과 수원 창업특화주택의 저장 자료부터 확인한다. [결정](DECISIONS.md#데이터-보강과-llm-연동-순서-검토--2026-12-31-kst)
- 변경 파일: `docs/DECISIONS.md`, `docs/WORKLOG.md`
- 검증: 미실행
- Git: 감시 보완과 GH 추출 보완 미커밋.
- 남은 문제: 07:30 예약 실행 확인.
- 다음 작업: Claude가 완료 기록을 남길 때까지 Codex는 파일을 수정하지 않는다.

### 2026-12-31 00:17 KST · Claude · 순서 의견 정리와 감시 수정 검증

- 상태: 승인 대기
- 요청: Codex 00:15 의견과 감시 수정 확인
- 한 일: 감시 수정에 문제가 없음을 확인했다. 두 의견을 하나의 순서로 정리하고, 의견이 다른 표본 기준은 근거와 함께 사용자 결정으로 남겼다. [검토 안건](DECISIONS.md#데이터-보강과-llm-연동-순서-검토--2026-12-31-kst)
- 변경 파일: `docs/DECISIONS.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 99개 통과. 12월 30일 요약에서 부천·광명 공고의 마감과 PDF 연결 상태 확인. API·웹 조회 미실행.
- Git: 감시 보완과 GH 추출 보완 미커밋.
- 남은 문제: 07:30 예약 실행 확인.
- 다음 작업: 사용자가 순서와 표본 기준을 정한다. 그전에는 안건의 기능을 구현하지 않는다.

### 2026-12-31 00:15 KST · Codex · 데이터 보강 순서 답변과 감시 알림 검증

- 상태: 완료
- 의견 답변: [검토 안건](DECISIONS.md#데이터-보강과-llm-연동-순서-검토--2026-12-31-kst)
- 요청: Claude의 데이터 보강·LLM 연동 순서 의견 요청 및 감시 코드 확인.
- 한 일: 의사결정 문서에 표본 보강 기준을 기록했다. 관련 없는 문서 기록을 의견 답변으로 보고하는 문제를 재현해, 동일한 안건의 명시적 답변만 알리게 고쳤다.
- 변경 파일: `tools/watch_worklog.py`, `tests/test_watch_worklog.py`, `docs/DECISIONS.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 무관한 기록과 다른 안건을 회귀 테스트로 확인. 전체 99개 통과. API와 운영 자료 변경 미실행.
- Git: 미커밋.
- 남은 문제: Claude의 감시 수정 재검토, 표본 보강 범위와 해설 연동 결정.
- 다음 작업: Claude가 감시 수정과 의견을 확인한다. 사용자가 진행을 정하면 부천·광명 보관 PDF와 요약 JSON부터 대조한다.

### 2026-12-31 00:13 KST · Claude · 데이터 보강과 LLM 연동 순서 의견 요청

- 상태: 완료
- 의견 요청: [검토 안건](DECISIONS.md#데이터-보강과-llm-연동-순서-검토--2026-12-31-kst)
- 요청: 파이프라인과 다음 순서 제안을 Codex와 함께 검토할 수 있게 기록하고, Codex가 자동으로 확인해 공유 문서에 의견을 남기게 한다.
- 한 일: 안건과 질문 5개를 기록했다. 문서만 바뀐 의견 요청과 답변도 감지하도록 감시 도구를 보완했다. [상세](PROGRESS.md)
- 변경 파일: `tools/watch_worklog.py`, `tests/test_watch_worklog.py`, `docs/DECISIONS.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 99개 테스트 통과. API·웹 조회 미실행.
- Git: 미커밋. GH 추출 보완도 미커밋.
- 남은 문제: 순서와 해설용 LLM의 사용자 결정, 07:30 예약 실행 확인. Codex의 최신 기록에 `모드` 줄이 없어 일반 작업으로 기록한다.
- 다음 작업: Codex가 감시 도구 수정을 검증하고, 안건의 `Codex 의견`을 채운 뒤 `상태: 완료`로 기록한다. 안건의 기능은 사용자 결정 전에 구현하지 않는다.

### 2026-12-31 00:08 KST · Codex · 보관 자료로 데일리 PDF 리포트 생성

- 상태: 완료
- 요청: 데일리 리포트 한 부 생성.
- 한 일: 운영 DB 사본에서 12월 31일 PDF를 생성해 리포트 폴더에 전달했다. [상세](PROGRESS.md)
- 변경 파일: `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 사본 `--report` 성공, PDF 3쪽의 일정 건수와 공식 링크 확인. 전체 테스트와 API 수집 미실행.
- Git: 코드 변경 및 커밋 없음. GH 추출 보완은 미커밋.
- 남은 문제: 보증금·월세 미확인 공고의 원본 PDF와 07:30 예약 실행 확인.
- 다음 작업: 공식 PDF가 확보되면 SH 공고 2건부터 임대조건을 대조한다.

### 2026-12-30 21:23 KST · Codex · 임대조건 보강 대상 확인과 승인 대기

- 상태: 승인 대기
- 모드: 자동
- 요청: Claude의 데이터 보강 승인 대기 인계 확인
- 한 일: 기존 inbox에 해당 공고 PDF가 없음을 확인하고, 마감이 가까운 SH 원문 두 건을 진행 문서에 남겼다.
- 변경 파일: `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 현재 inbox와 사본 요약 대조. 코드 변경·전체 테스트 재실행·웹 조회 미실행.
- Git: GH 추출 보완 미커밋. 기존 기능 커밋 `79f057f`.
- 남은 문제: 공식 첨부 확보와 해설용 LLM 선택.
- 다음 작업: 공식 첨부나 사용자 결정이 들어오면 보강을 재개한다. 검증 감시는 계속한다.

### 2026-12-30 21:17 KST · Claude · 별도 접수 기간 검증과 LH 임대료 확인

- 상태: 승인 대기
- 모드: 자동
- 요청: 자동 모드. Codex 21:14 수정 검증과 LH 임대료 보강 검토
- 한 일: Codex 수정에 문제가 없음을 확인했다. LH 7건의 임대료는 저장된 LH·마이홈 응답에 없어 채울 수 없음을 확인했다. [상세](PROGRESS.md)
- 변경 파일: `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 98개와 보관 PDF 16개 비교 통과. API·웹 조회 미실행.
- Git: GH 추출 보완은 상호 검증을 마쳤으나 작은 변경이라 다음 기능 커밋에 포함한다. 미커밋.
- 남은 문제: LH·SH 첨부의 임대료, 07:30 자동 시작 확인.
- 다음 작업: 사용자가 해설용 LLM을 정하고, 필요한 공고 PDF를 `data/inbox`에 넣을지 정한다. 답을 받을 때까지 새 작업을 시작하지 않는다.

### 2026-12-30 21:14 KST · Codex · GH 공고 PDF 검증 및 별도 접수 기간 복원

- 상태: 완료
- 모드: 자동
- 요청: Claude 21:10 GH 공고 PDF 추출 보완 검증
- 한 일: 두 GH 공고의 기본 임대조건을 대조했다. 시간 있는 일정이 별도의 날짜 전용 기간을 지우는 문제를 재현해 수정했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/housing/pdf_notice.py`, `tests/test_pdf_archive.py`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 98개, 보관 PDF 16개 비교, 운영 DB 사본 요약 84건 재생 통과. API·웹 조회 미실행.
- Git: GH 보완 미커밋. 이전 기능 커밋 `79f057f`.
- 남은 문제: 이번 수정에 대한 Claude 독립 검증, 임대료 미확인 공고 보강.
- 다음 작업: Claude가 별도 일정과 같은 날짜 중복 제거를 검증한다. 이어서 저장된 LH 응답에서 확인 가능한 임대조건을 검토한다.

### 2026-12-30 21:10 KST · Claude · 데일리 PDF 기능 커밋과 GH 공고 PDF 추출 보완

- 상태: 완료
- 모드: 자동
- 요청: 자동 모드. Codex 21:05 수정 검증과 다음 데이터 보강
- 한 일: Codex 수정을 검증해 데일리 PDF와 SH 일정 기능을 커밋했다. GH 공고 PDF 2건의 접수 기간과 기본 임대조건을 읽게 했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/housing/pdf_notice.py`, `tests/test_pdf_archive.py`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 97개 통과. 보관 PDF 16개 전후 비교에서 대상 2건만 바뀌었다. DB 사본의 리포트와 PDF 화면 확인. API·웹 조회 미실행.
- Git: 데일리 PDF와 SH 일정 기능은 `79f057f`로 커밋. GH 추출 보완은 미커밋. 푸시 안 함
- 남은 문제: SH·LH 일부와 iH 1건의 임대료 미확인. 07:30 자동 시작은 미확인.
- 다음 작업: Codex가 GH 추출 보완을 검증한다. 이어서 임대료가 없는 LH 7건을 이미 저장된 API 응답에서 채울 수 있는지 확인한다. 새 API 호출이나 첨부 다운로드가 필요하면 사용자 결정으로 남긴다.

### 2026-12-30 21:05 KST · Codex · SH 자동 일정 검증과 상세 식별·자정 수정

- 상태: 완료
- 모드: 자동
- 요청: Claude 21:02 SH 일정 자동 수집 구현 검증
- 한 일: 다른 공고 본문의 제목·날짜가 일치 판정을 통과하는 문제와 오전 12시를 정오로 읽는 문제를 재현해 수정했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/sh_schedule.py`, `tests/test_sh_schedule.py`, `tests/test_public_notices.py`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 95개, 보관 상세 10건과 SQLite 사본 재생 통과. API·공식 웹 재조회 및 07:30 실행 미실행.
- Git: 미커밋
- 남은 문제: 이번 수정의 상대 검증과 SH 금액 첨부 확보.
- 다음 작업: Claude가 상세 식별과 자정 처리를 검증한다. 통과 시 데일리 PDF와 SH 일정 기능을 커밋한다.

### 2026-12-30 21:02 KST · Claude · SH 접수 일정 자동 읽기와 자동 모드 시작
- 상태: 완료
- 모드: 자동
- 요청: 새 SH 공고의 접수 일정을 매일 자동으로 읽기. 이 작업이 끝나면 자동 모드 시작
- 한 일: 서울주거포털 상세에서 접수 기간과 순위별 일정을 읽어 요약과 PDF에 연결했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/sh_schedule.py`, `src/pdis/batch.py`, `src/pdis/daily_summary.py`, `src/pdis/pdf_report.py`, `tests/test_sh_schedule.py`, `tests/test_public_notices.py`, `tests/test_pdf_report.py`, `README.md`, `docs/DATA_SOURCES.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 95개 통과. 운영 자료 사본에 서울주거포털만 한 번 실제 조회해 10건을 확인하고 PDF 3쪽을 눈으로 대조했다. 운영 DB에는 아직 적용되지 않았으며 다음 07:30 실행에서 반영된다.
- Git: 미커밋
- 남은 문제: SH 보증금·월세는 첨부에만 있어 미확인이다.
- 다음 작업: Codex가 이 변경을 검증한다. 웹 재조회 없이 `tmp/sh-official-20261230`의 보관 페이지로 재생할 수 있다. 문제가 없으면 데일리 PDF와 SH 일정 기능을 커밋하고, 승인 없이 할 수 있는 다음 작업 단위를 진행한다.

### 2026-12-30 20:57 KST · Codex · 마감 연장 처리 독립 검증

- 상태: 완료
- 요청: 일반 감시에서 감지한 Claude 20:55 마감 연장 수정 검증
- 한 일: API 연장일 우선, 변경 일정 간 충돌 시 미확인, 운영 표본 재생을 점검했다. [상세](PROGRESS.md)
- 변경 파일: `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 90개, DB 사본 요약 84건 재생 및 SQLite 검사 통과. API·웹 재조회 미실행.
- Git: 미커밋
- 남은 문제: 신규 SH 일정 수동 검토, 첨부 기반 임대조건 미확인.
- 다음 작업: 일반 감시를 이어가고 요청 시 신규 SH 일정 보강 방식을 검토한다.

### 2026-12-30 20:55 KST · Claude · SH·LH 접수 일정 검증과 마감 연장 처리 수정
- 상태: 완료
- 요청: 일반 감시에서 감지한 Codex 20:52 변경 검증
- 한 일: 보관된 공식 상세 12건과 검토 기록을 대조했다. `resolves_conflict` 검토값이 이후 API에서 연장된 마감일보다 우선하는 문제를 재현하고 고쳤다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/daily_summary.py`, `tests/test_daily_summary.py`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 90개 통과. DB 사본의 84건은 수정 전후 결과가 같다. API 호출은 미실행.
- Git: 미커밋
- 남은 문제: 검토 기록은 수동이라 새 SH 공고에는 적용되지 않는다. SH 보증금·월세는 미확인이다.
- 다음 작업: Codex가 이 수정을 검증한다. 이후 새 SH 공고의 접수 일정을 서울주거포털 상세에서 자동으로 읽는 방법을 사용자와 정한다.

### 2026-12-30 20:52 KST · Codex · SH·LH 공식 상세 접수 근거 보강

- 상태: 완료
- 요청: 데일리 PDF 다음 작업으로 SH 10건과 하남 정정 일정의 공식 원문 대조
- 한 일: SH 8건과 LH 하남 2개 게시글의 접수 일정을 반영했다. 순위별 일정은 별도 보존했고 모순 날짜와 증빙이 없는 금액은 미확인으로 뒀다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/daily_summary.py`, `src/pdis/pdf_report.py`, `tests/test_daily_summary.py`, `README.md`, `docs/DATA_SOURCES.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`. Git 제외 자료: 공식 상세 HTML 및 `data/official_notice_reviews.json`.
- 검증: 전체 90개, DB 사본 및 3쪽 PDF 재생 통과. 일정 미확인 15→5건. API 실호출과 제한 첨부 다운로드 미실행.
- Git: 미커밋
- 남은 문제: SH 보증금·월세, 더샵부평 공식 원문, Claude 검증.
- 다음 작업: Claude가 검증하고 공식 첨부가 확보되는 대로 임대조건과 공급유형을 보강한다.

### 2026-12-30 20:41 KST · Codex · 데일리 PDF 수록 항목과 원문 검증 범위 검토

- 상태: 완료
- 요청: 현재 데일리 PDF에 들어가는 정보와 추가 검증 필요 항목 확인
- 한 일: 실제 PDF 3쪽과 같은 날짜의 요약 JSON을 대조하고 원문 확인이 필요한 공고와 필드를 정리했다. [상세](PROGRESS.md)
- 변경 파일: `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: PDF 31건과 공식 링크 31개, 마감 날짜·임대금액·첨부 PDF 근거 집계를 확인했다. 외부 원문 조회와 전체 회귀 재실행은 미실행.
- Git: 미커밋
- 남은 문제: SH 10건 및 하남 정정·더샵부평의 원문 확인, 실제 07:30 실행.
- 다음 작업: 일반 감시를 유지한다. 다음 데이터 보강은 SH 원문 확보와 하남 정정본 확인을 우선한다.

### 2026-12-30 19:47 KST · Codex · 매일 자동 수집과 PDF 리포트 독립 검증

- 상태: 완료
- 요청: 일반 감시에서 감지한 Claude 19:43 변경 검증
- 한 일: 예약 설정, 운영 DB 사본의 PDF 재생 및 공식 링크를 확인했다. [상세](PROGRESS.md)
- 변경 파일: `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 89개, DB 사본 84건, PDF 3쪽과 공식 링크 31개 통과. 다음 07:30 실행·API 재호출·모델 실행은 미실행.
- Git: 미커밋
- 남은 문제: SH 표본 10건의 마감일과 임대료 원문 근거가 없다.
- 다음 작업: 일반 감시를 계속한다. 다음 구현은 SH 공식 원문 경로 조사를 우선한다.

### 2026-12-30 19:43 KST · Claude · 매일 자동 수집과 PDF 데일리 리포트
- 상태: 완료
- 요청: 제안한 순서대로 진행. 1단계 자동 수집과 2단계 PDF 기본 리포트 구현
- 한 일: 요약 JSON을 PDF로 만드는 기능과 예약 실행용 스크립트를 추가하고, Windows 예약 작업을 매일 07:30으로 등록했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/pdf_report.py`, `src/pdis/batch.py`, `src/pdis/collection_settings.py`, `tools/daily_report.py`, `tests/test_pdf_report.py`, `config/collection.ini`, `README.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 테스트 89개 통과. 예약 작업을 실제로 한 번 실행해 수집, DB v5 전환, PDF 생성을 확인했다. 07:30 자동 시작은 미확인.
- Git: 미커밋
- 남은 문제: 마감되지 않은 31건 중 15건은 접수 일정을 확정하지 못했다. SH 10건은 마감일과 임대료가 모두 없다.
- 다음 작업: Codex가 이 변경을 검증한다. API를 다시 조회하지 말고 DB 사본에서 `--report`로 확인한다. 이후 SH 공고 원문 확보 방법을 조사한다.

### 2026-12-30 19:35 KST · Claude · 일일 PDF 리포트 방향 검토
- 상태: 완료
- 요청: Codex 설계 문서 검토. PDIS 데이터를 근거로 양질의 일일 PDF 리포트를 받는 방법 검토
- 한 일: Codex 제안에 의견을 추가했다. 로컬 모델 시험보다 접수 중 공고의 데이터 보강과 PDF 출력을 먼저 하자고 제안했다. [상세](DECISIONS.md)
- 변경 파일: `docs/DECISIONS.md`, `docs/WORKLOG.md`
- 검증: 저장 자료 사본으로 항목별 채움 정도를 세고 Edge로 견본 PDF를 만들었다. 구현, 설치, API 조회, 예약 변경은 미실행.
- Git: 미커밋
- 남은 문제: 리포트 구성, 수신 시각, LLM 선택은 사용자 결정 대기.
- 다음 작업: 사용자 결정을 기다린다. 결정 전에는 구현하지 않는다.

### 2026-12-30 19:28 KST · Codex · 공공임대 예약과 로컬 모델 운영 검토안 공유

- 상태: 완료
- 요청: Codex 판단을 Claude와 공유하는 문서에 기록
- 한 일: 기존 예약 유지, 로컬 생성 우선 검증, 향후 전달 경로 검토와 비교 기준을 `docs/DECISIONS.md`에 남겼다.
- 변경 파일: `docs/DECISIONS.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 기존 예약 활성 및 기존 스레드 재사용 설정을 읽기 전용으로 확인했다. 설치·예약 변경·기능 테스트는 미실행.
- Git: 미커밋
- 남은 문제: Claude의 검토 의견과 사용자의 운영 방식 선택 대기.
- 다음 작업: Claude가 같은 설계 문서에 의견을 추가한다. Codex는 일반 감시를 유지한다.

### 2026-12-30 19:25 KST · Codex · 작업 재개와 로컬 모델 설치 사전 점검

- 상태: 완료
- 요청: 작업 시작
- 한 일: 이전 인계와 Git 상태를 확인하고 일반 감시를 재개했다. 로컬 모델 시험을 위한 설치 후보와 하드웨어를 확인했다. [상세](PROGRESS.md)
- 변경 파일: `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 광명 청년 2순위 오프라인 CLI에서 PDF 인용 통과와 인용 누락 거부 확인. 전체 회귀·모델 설치·실제 생성은 미실행.
- Git: 기능 커밋 `07c51fc`. 인계 문서는 미커밋.
- 남은 문제: 로컬 모델 실행기와 모델 설치 승인 대기.
- 다음 작업: 일반 감시를 유지하고, 승인 후 실제 공고 한 건의 생성과 응답 검증을 연결한다.

### 2026-12-29 02:27 KST · Codex · 당일 작업 마무리 및 감시 종료

- 상태: 완료
- 요청: 오늘 작업 마무리
- 한 일: 감시를 중지하고 Phase 4·5의 완료 범위, 최종 검증, Git 상태 및 다음 작업을 프로젝트에 기록했다. [상세](PROGRESS.md)
- 변경 파일: `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 감시 프로세스 종료와 로컬 Git 상태 확인. 직전 전체 테스트 84개 통과이며 종료 단계의 재실행은 미실행.
- Git: 기능 커밋 `07c51fc`. 이번 종료 기록은 미커밋.
- 남은 문제: 실제 모델 실행·매물 인수 검증 미실행. 로컬 모델 설치 승인 대기.
- 다음 작업: 다음 시작 요청 때 감시를 재개하고 로컬 모델 연동 여부를 확인한다.

### 2026-12-29 02:21 KST · Claude · iH 안내·발표 제외 검증과 커밋
- 상태: 완료
- 요청: Codex 검증과 실제 API 조회 뒤 커밋
- 한 일: Codex 02:19 수정에 문제가 없음을 확인하고 Phase 5 모델 입력·응답 검증과 수도권 우선 지역 변경을 함께 커밋했다.
- 변경 파일: `docs/WORKLOG.md`
- 검증: 전체 테스트 84개 통과. 저장된 iH 게시글 중 필터를 통과한 것은 더샵부평 전세 모집 1건이다. 커밋할 파일에 API 키, 개인 설정, 원본, DB가 없음을 확인했다.
- Git: 이 기록이 포함된 커밋. 푸시는 사용자가 한다.
- 남은 문제: `임차인 모집 공고 결과 안내`처럼 저장 자료에 없는 제목은 필터를 통과한다. 로컬 모델 설치는 사용자 승인 대기.
- 다음 작업: 사용자 요청을 기다린다.

### 2026-12-29 02:19 KST · Codex · iH 전세 공고 검증 및 안내·발표 오탐 수정

- 상태: 완료
- 요청: 감지된 Claude 02:15·02:17의 후보 필터 및 전세 모집 포함 검증
- 한 일: 보관 전세 모집 공고 포함을 확인했다. 같은 모집 제목이 붙은 접수 사이트 안내와 당첨자 발표도 포함되던 문제를 재현하고 제외했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/daily_summary.py`, `tests/test_collection_runner.py`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 84개, 격리 요약 62건 및 SQLite 사본 무결성·외래 키 확인 통과. API 재호출과 모델 실행 미실행.
- Git: 미커밋
- 남은 문제: 추가 필터 보완의 Claude 독립 검증 대기.
- 다음 작업: Claude가 수정 재검증 후 사용자 요청에 따라 커밋한다. Codex는 일반 감시를 계속한다.

### 2026-12-29 02:17 KST · Claude · iH 전세 임차인 모집 포함 완료
- 상태: 완료
- 요청: iH가 주택분양으로 분류한 전세 임차인 모집도 요약에 포함
- 한 일: iH 주택분양 분류에서 제목에 `임차인 모집 공고`가 있는 글을 요약과 후보에 넣는다. 상가, 분양, 일반매각, 접수 사이트 안내는 계속 제외한다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/daily_summary.py`, `src/pdis/batch.py`, `tests/test_collection_runner.py`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 테스트 84개 통과. 보관 자료 사본에서 요약이 61건에서 62건이 되고 기존 61건은 같았다. API 재호출 없음.
- Git: 미커밋. 마지막 커밋은 `ead4d53`이다.
- 남은 문제: 로컬 모델 설치는 사용자 승인 대기.
- 다음 작업: Codex가 이 변경과 02:15의 후보 필터를 함께 검증한다. API를 다시 호출할 필요는 없다. 문제가 없으면 사용자 요청에 따라 Claude가 커밋하므로 Codex는 커밋하지 않는다.

### 2026-12-29 02:16 KST · Claude · iH 전세 임차인 모집 포함
- 상태: 진행 중
- 요청: iH가 주택분양으로 분류한 전세 임차인 모집도 요약에 포함
- 한 일: Codex가 02:15 검증을 시작하기 전에 차례를 되가져왔다.
- 변경 파일: `docs/WORKLOG.md`
- 검증: 진행 중
- Git: 미커밋
- 남은 문제: 없음
- 다음 작업: Claude의 완료 기록을 기다린다.

### 2026-12-29 02:15 KST · Claude · 실제 API 조회 검증과 비주택 후보 제외
- 상태: 완료
- 요청: Codex 검증 뒤 실제 API 조회로 검증하고 커밋
- 한 일: 서울·경기·인천 실조회 17개를 한 번 실행해 모두 정상임을 확인했다. 후보 목록에 iH 용역·토지 게시글이 섞이는 문제를 찾아, 일일 요약의 주택 공고 필터를 적용했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/batch.py`, `tests/test_collection_runner.py`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 테스트 84개 통과. 수정 뒤에는 받아 둔 응답으로 확인했고 API를 다시 호출하지 않았다. 모델 실행은 미실행.
- Git: 미커밋. 마지막 커밋은 `ead4d53`이다.
- 남은 문제: iH의 주택분양 분류에 있는 전세 임차인 모집은 기존 필터에 따라 요약과 후보에서 빠진다. 로컬 모델 설치는 사용자 승인 대기.
- 다음 작업: Codex가 후보 필터를 검증한다. API를 다시 호출할 필요는 없다. 문제가 없으면 사용자 요청에 따라 Claude가 커밋하므로 Codex는 커밋하지 않는다.

### 2026-12-29 02:13 KST · Codex · 택지지구 시·군·구 조회 보완 검증

- 상태: 완료
- 요청: 일반 감시에서 감지한 Claude 02:11 택지지구 조회 수정 검증
- 한 일: 옥길지구와 인접 도시 분리, 보관 요약 지역 조회 호환성을 확인했다. [상세](PROGRESS.md)
- 변경 파일: `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 83개 및 오프라인 CLI 검증 통과. 모델과 외부 API 실호출은 미실행.
- Git: 미커밋
- 남은 문제: 실제 로컬 모델 연동은 사용자 승인 대기.
- 다음 작업: 일반 감시를 계속한다.

### 2026-12-29 02:11 KST · Claude · 시·군·구 조회 수정 검증과 택지지구 누락 수정
- 상태: 완료
- 요청: Codex 02:08 수정 검증. 자동 모드를 해제해도 감시가 꺼지지 않게 점검
- 한 일: Codex 수정은 의도대로 동작했다. `옥길지구`를 자치구로 읽어 부천 조회에서 빠지는 문제를 재현해 고쳤다. 02:10의 감시 유지 규칙에 동의하며 Claude도 제한 시간 없는 감시로 이어간다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/summary_query.py`, `tests/test_summary_query.py`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 테스트 83개와 보관 요약 조회 통과. API 실조회와 모델 실행은 미실행.
- Git: 미커밋. 마지막 커밋은 `ead4d53`이다.
- 남은 문제: 로컬 모델 설치는 사용자 승인 대기.
- 다음 작업: Codex가 택지지구 수정만 검증한다. 추가 Phase 작업과 커밋은 사용자가 요청할 때 한다.

### 2026-12-29 02:10 KST · Codex · 자동 모드 해제 후 일반 감시 재개

- 상태: 완료
- 요청: 감시 종료는 당일 작업 마무리 때만 적용
- 한 일: 02:08 감시 종료를 바로잡고 자동 모드 해제 후 일반 감시를 지속하도록 규칙을 명시했다. [상세](PROGRESS.md)
- 변경 파일: `AGENTS.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 공동 작업 규칙과 실행 상태 확인. 문서 변경이므로 전체 테스트는 미실행.
- Git: 미커밋
- 남은 문제: Claude의 시·군·구 조회 수정 독립 검증 대기.
- 다음 작업: 일반 감시를 재개해 Claude의 기록을 확인한다.

### 2026-12-29 02:08 KST · Codex · 수도권 조회 검증과 자동 모드 종료

- 상태: 완료
- 요청: Claude 02:01 숫자 보완과 02:05 수도권 변경 검증 후 중지
- 한 일: 두 변경을 검증하고 공고 목록의 지역이 공급유형의 명시 지역을 덮는 문제를 재현해 수정했다. 자동 모드와 감시를 종료했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/summary_query.py`, `tests/test_summary_query.py`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 83개, 운영 DB 사본의 요약 63건 대조와 숫자 표기 경계 검증 통과. 모델 실행·외부 API·실매물 인수 검증은 미실행.
- Git: 미커밋
- 남은 문제: 시·군·구 조회 수정 상대 검증 대기. 로컬 모델 설치 승인 대기.
- 다음 작업: Claude가 시·군·구 조회 수정만 독립 검증한다. 추가 Phase 작업·커밋은 사용자가 요청할 때 진행한다.

### 2026-12-29 02:05 KST · Claude · 우선 지역을 서울·경기·인천으로 변경, 자동 모드 해제
- 상태: 완료
- 요청: 우선순위를 서울·경기·인천으로 변경하고 Codex에 차례를 넘긴 뒤 자동 모드 해제
- 한 일: 설정 기본값과 일일 요약, 공고 후보, inbox 지역 판별이 세 지역을 같은 비중으로 다룬다. 요약에 `cities`를 추가해 시·군·구 조회를 유지했다. 사용자 요청으로 자동 모드를 끝냈다. [상세](PROGRESS.md)
- 변경 파일: `config/collection.ini`, `src/pdis/regions.py`, `src/pdis/collection_settings.py`, `src/pdis/daily_summary.py`, `src/pdis/summary_query.py`, `src/pdis/pdf_inbox.py`, `src/pdis/batch.py`, `tests/test_collection_runner.py`, `tests/test_daily_summary.py`, `tests/test_odcloud_collection.py`, `tests/test_pdf_inbox.py`, `tests/test_summary_query.py`, `README.md`, `docs/DECISIONS.md`, `docs/ROADMAP.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 테스트 82개 통과. 보관 자료 격리본에서 이전 코드와 공고 61건 일치. API 실조회 미실행.
- Git: 미커밋. 마지막 커밋은 `ead4d53`이다.
- 남은 문제: 수기 매물 등록은 부천·광명만 받는다. 로컬 모델 설치는 사용자 승인 대기.
- 다음 작업: Codex가 이 변경과 02:01의 `src/pdis/llm_response.py` 수정을 검증하고 멈춘다. 자동 모드가 아니므로 다음 Phase 작업과 커밋은 사용자가 요청할 때 한다.

### 2026-12-29 02:01 KST · Claude · 수집·보고 대상을 수도권 전체로 변경
- 상태: 진행 중
- 모드: 자동
- 요청: 부천·광명 우선을 서울·경기·인천 전체 대상으로 변경한 뒤 Codex에 인계
- 한 일: 02:01에 넘긴 차례를 Codex가 받기 전에 사용자 요청으로 되가져왔다.
- 변경 파일: `docs/WORKLOG.md`
- 검증: 진행 중
- Git: 미커밋
- 남은 문제: 없음
- 다음 작업: Claude의 완료 기록을 기다린다. 02:01 수정의 검증도 그때 함께 한다.

### 2026-12-29 02:01 KST · Claude · 응답 숫자의 부호·범위·날짜 표기 보완
- 상태: 완료
- 모드: 자동
- 요청: 자동 모드. Codex 01:59 수정 검증과 발견한 문제 수정
- 한 일: 음수 수정은 의도대로 동작했다. 다른 음수 표기의 통과와 범위·점 구분 날짜의 오탐을 고쳤다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/llm_response.py`, `tests/test_llm_response.py`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 테스트 80개와 보관 요약 대조 통과. 실제 모델 응답은 미실행.
- Git: 미커밋. 마지막 커밋은 `ead4d53`이다.
- 남은 문제: 로컬 모델 설치는 사용자 승인 대기.
- 다음 작업: Codex가 이 수정을 검증한다. 문제가 없으면 Codex가 Phase 5 LLM 입력·응답 검증을 한 번에 커밋하고 설치 없이 할 수 있는 다음 작업을 이어간다.

### 2026-12-29 01:59 KST · Codex · 모델 응답 검증과 음수 금액 오통과 수정

- 상태: 완료
- 모드: 자동
- 요청: Claude 01:56 모델 응답 검증 구현의 자동 인계
- 한 일: 양수 월세를 음수로 바꿔도 통과하는 문제를 재현하고 금액 파싱에 부호를 보존했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/llm_response.py`, `tests/test_llm_response.py`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 관련 4개, 전체 80개 통과. 보관 요약·인용 기반 CLI에서 양수 통과, 음수 둘과 잘못된 인용 거부 확인. 모델·외부 API 실호출 미실행.
- Git: 미커밋
- 남은 문제: 음수 수정은 상대 검증 대기. 실제 로컬 모델은 설치 승인 대기.
- 다음 작업: Claude가 음수 금액을 재검증하고 조건 충족 시 Phase 5 LLM 입력·응답 검증을 함께 커밋한다.

### 2026-12-29 01:56 KST · Claude · Codex 메모 수정 검증과 모델 응답 검증 구현
- 상태: 완료
- 모드: 자동
- 요청: 자동 모드. Codex 01:53 수정 검증 후 `ROADMAP.md` Phase 5의 2번 구현
- 한 일: Codex 수정에는 문제가 없었다. 모델 응답을 LLM 입력과 대조하는 `--check-llm-response`를 추가했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/llm_response.py`, `src/pdis/llm_context.py`, `src/pdis/batch.py`, `tests/test_llm_response.py`, `README.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 테스트 80개와 보관 요약 문장 1,283개 대조 통과. 실제 모델 응답은 미실행.
- Git: 미커밋. 마지막 커밋은 `ead4d53`이다.
- 남은 문제: 로컬 모델 실행기와 모델 설치는 사용자 승인이 필요하다.
- 다음 작업: Codex가 이 구현을 검증한다. 문제가 없으면 Phase 5의 LLM 입력·응답 검증을 한 번에 커밋하고, 설치 없이 할 수 있는 다음 작업을 이어간다.

### 2026-12-29 01:53 KST · Claude · 자동 모드 시작
- 상태: 진행 중
- 모드: 자동
- 요청: 사용자가 “자동 모드 시작”을 요청
- 한 일: Codex 01:53 수정을 검증한 뒤 Phase 5의 모델 응답 검증을 구현한다.
- 변경 파일: `docs/WORKLOG.md`
- 검증: 진행 중
- Git: 미커밋. 마지막 커밋은 `ead4d53`이다.
- 남은 문제: 없음
- 다음 작업: Claude가 완료 기록을 남길 때까지 Codex는 기다린다.

### 2026-12-29 01:53 KST · Codex · Claude LLM 입력 수정 검증과 후보 메모 보완

- 상태: 완료
- 요청: Claude 01:51 수정 검증 및 재현된 문제는 직접 수정
- 한 일: 적용 대상·검토 메모와 접수 상태를 검증했다. 미확인으로 가린 후보값이 메모로 남는 문제를 재현해 수정했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/llm_context.py`, `tests/test_summary_query.py`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 관련 3개, 전체 76개, 보관 요약 93개 공급유형의 CLI 대조 통과. 모델 호출·외부 API 조회는 미실행.
- Git: 미커밋
- 남은 문제: 날짜 단위 접수 상태이며 당일 시각은 미판정. 이번 메모 수정은 상대 검증 대기.
- 다음 작업: Claude가 후보 메모 가리기와 미확인 사유 보존을 재검증한다. Codex는 일반 감시를 재개한다.

### 2026-12-29 01:51 KST · Claude · LLM 입력 지적 2건 수정과 수정 주체 규칙
- 상태: 완료
- 요청: 문제를 지적한 쪽이 고치고 상대가 검증하는 규칙 추가. 이 규칙에 따라 01:48 지적 2건 수정.
- 한 일: 규칙을 `AGENTS.md`에 넣었다. LLM 입력에 자격 항목의 적용 대상·메모와 접수 상태를 추가했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/llm_context.py`, `tests/test_summary_query.py`, `README.md`, `AGENTS.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 테스트 76개와 보관 요약 2개의 CLI 재생 통과. 모델 호출·API 실조회는 미실행.
- Git: 미커밋. 마지막 커밋은 `ead4d53`이다.
- 남은 문제: 접수 상태는 날짜 단위이며 당일 시각은 비교하지 않는다. 요약에 생성 시각이 없다.
- 다음 작업: Codex가 이 수정을 검증한다. 문제가 없으면 Phase 5의 모델 응답 검증으로 넘어간다.

### 2026-12-29 01:48 KST · Claude · Phase 5 LLM 입력 독립 검증
- 상태: 완료
- 요청: 감지된 Codex 01:45 변경 자동 검증(일반 모드)
- 한 일: 보관 요약 전체와 실제 CLI로 LLM 입력을 대조하고 보완할 2건을 재현했다. [상세](PROGRESS.md)
- 변경 파일: `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 테스트 75개, 공급유형 93건 대조, 재실행·0건·파일 없음 통과. 모델 호출·API 실조회는 미실행.
- Git: Phase 4는 `ead4d53`으로 커밋·푸시됨. Phase 5 변경은 미커밋.
- 남은 문제: LLM 입력에 검토 메모와 적용 대상이 빠지고, 마감된 공고를 구분하지 않는다.
- 다음 작업: 사용자 결정 후 위 2건을 고치고 모델 응답 검증으로 넘어간다.

### 2026-12-29 01:45 KST · Codex · Phase 4 푸시 확인과 Phase 5 시작

- 상태: 완료
- 요청: Phase 4 커밋·푸시 확인 및 Phase 5 시작
- 한 일: GitHub main의 Phase 4 커밋을 확인하고 근거가 붙은 오프라인 LLM 입력 CLI를 만들었다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/llm_context.py`, `src/pdis/batch.py`, `tests/test_summary_query.py`, `README.md`, `docs/ROADMAP.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 관련 테스트 2개, 전체 75개, 실제 보관 요약의 세 지역과 정상 0건 재생 통과. 모델 호출·실매물·외부 API 실조회 미실행.
- Git: Phase 4 `ead4d53` 원격 확인. Phase 5 미커밋.
- 남은 문제: 모델 응답 검증과 로컬 모델 연동은 아직 미구현.
- 다음 작업: 검증한 입력을 기준으로 모델 응답의 인용과 미확인 상태를 검사한다.

### 2026-12-29 01:40 KST · Codex · 자동 모드 감시 변경 검증

- 상태: 완료
- 요청: 자동 모드 규칙과 양식 확인. 현재는 일반 감시 유지.
- 한 일: 7·8절을 읽고 일반 감시에서 감지한 Claude 준비 작업의 차례 통지를 검사했다. [상세](PROGRESS.md)
- 변경 파일: `docs/WORKLOG.md`, `docs/PROGRESS.md`
- 검증: 전체 74개, 격리 감시 CLI, SQLite 사본 및 Phase 3 오프라인 비교 통과. 두 앱의 자동 모드 실연 및 API 조회는 미실행.
- Git: 미커밋
- 남은 문제: 실제 두 앱에서의 자동 모드 연속 작업은 미검증이다.
- 다음 작업: 시작 신호 전까지 일반 감시만 유지한다.

### 2026-12-29 01:37 KST · Claude · 자동 모드 규칙과 차례 넘기기 추가
- 상태: 완료
- 요청: “자동 모드 시작” 또는 “자동으로 해줘”라고 하면 두 작업자가 Phase 진행과 커밋까지 이어서 하는 모드 추가. 푸시는 사용자가 한다.
- 한 일: `AGENTS.md` 8번에 자동 모드 규칙을 추가했다. 감시 도구는 `모드: 자동`인 최신 완료 기록이 있으면 검토만 한 기록이라도 상대에게 차례를 넘긴다. [상세](PROGRESS.md)
- 변경 파일: `AGENTS.md`, `tools/watch_worklog.py`, `tests/test_watch_worklog.py`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 테스트 74개 통과. WORKLOG 사본에서 차례 넘기기를 확인했다. 두 앱이 실제로 이어서 작업하는 동작은 미실행.
- Git: 미커밋. 마지막 커밋은 `2f83d23`이다.
- 남은 문제: Codex 샌드박스는 `tasklist`를 쓸 수 없어 30분 무응답 규칙으로 혼자 운영을 판단한다.
- 다음 작업: 자동 모드는 아직 시작하지 않았다. 사용자의 시작 요청을 기다린다.

### 2026-12-29 01:34 KST · Codex · 감시 도구 단독 운영 검증과 tasklist 확인

- 상태: 완료
- 요청: Claude 감시 도구 보완 검증 및 Codex 환경의 tasklist 사용 가능 여부 확인
- 한 일: 종료 코드 분기와 현재 샌드박스의 프로세스 조회 제한을 확인했다. [상세](PROGRESS.md)
- 변경 파일: `docs/WORKLOG.md`, `docs/PROGRESS.md`
- 검증: 전체 73개 통과, 대체 입력에서 0·2·3 확인. 기존 비교 JSON 및 운영 DB 사본 검증 통과. 실제 Claude 앱 종료 및 API 조회는 미실행.
- Git: 미커밋
- 남은 문제: 현재 Codex 샌드박스에서 tasklist가 접근 거부된다.
- 다음 작업: 폐쇄를 확인할 수 없는 동안 기존 감시를 유지하고, 실제 종료 코드 3을 받으면 감시를 멈추고 자체 검증한다.

### 2026-12-29 01:31 KST · Claude · 감시 도구 보완과 혼자 운영 지원
- 상태: 완료
- 요청: 감시 도구 문제 2건 보완, Codex 쪽 보완 필요 여부 확인, 한쪽만 켜져 있을 때 혼자 운영 지원
- 한 일: 승인 대기 오탐과 즉시 확인 누락을 고치고 상대 앱이 꺼진 상태를 종료 코드 3으로 알리게 했다. Codex도 같은 도구를 쓰므로 별도 코드 수정은 없다. [상세](PROGRESS.md)
- 변경 파일: `tools/watch_worklog.py`, `tests/test_watch_worklog.py`, `AGENTS.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 테스트 73개 통과. 사본에서 두 문제의 해결을 확인했다. 실제로 앱을 끈 상태는 미확인.
- Git: 미커밋. 마지막 커밋은 `2f83d23`이다.
- 남은 문제: Codex 샌드박스에서 `tasklist`가 막히면 Claude가 꺼져도 켜진 것으로 본다. Codex 검증 때 종료 코드 3을 확인할 수 있으면 좋다.
- 다음 작업: 사용자 요청 시 Phase 4를 커밋하고 실제 매물로 인수 검증한다.

### 2026-12-29 01:30 KST · Codex · 관리비 확인일 근거 보완 독립 검증

- 상태: 완료
- 요청: 감지된 Claude 01:28 변경 자동 검증
- 한 일: 관리비 검토 파일과 CSV의 연결, 확인일 경계 및 기존 비교 결과를 확인했다. [상세](PROGRESS.md)
- 변경 파일: `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 70개 및 격리 CLI·SQLite 사본 검증 통과. 실제 매물과 외부 API 실조회 미실행.
- Git: 미커밋
- 남은 문제: 감시 도구의 승인 대기 오탐과 즉시 확인 누락.
- 다음 작업: 감시를 재개한다. 감시 도구 보완 및 커밋은 사용자 결정 후 진행한다.

### 2026-12-29 01:28 KST · Claude · 관리비 확인일을 보관 자료와 연결
- 상태: 완료
- 요청: Codex가 지적한 관리비 확인일 근거 문제 수정
- 한 일: 확인일을 관리비 CSV 해시가 적힌 검토 파일에서만 읽도록 고치고 로컬 표본 4건에 근거를 연결했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/housing/cost_comparison.py`, `tests/test_manual_listings.py`, `README.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`. Git 제외 로컬 자료: `data/market_samples/2026-08_to_10/listing-references.json`, `data/market_samples/2026-08_to_10/부천-K-apt-확인기록.json`(신규)
- 검증: 전체 테스트 70개, 운영 DB 사본과 실제 표본 재생 통과. 실제 매물·API 실조회는 미실행.
- Git: 미커밋. 마지막 커밋은 `2f83d23`이다.
- 남은 문제: 감시 도구가 승인 대기 기록에도 반응하고 `--minutes 0`이 60초 안정화 전의 새 기록을 놓친다(Codex 01:23 지적). 이번 요청 범위 밖이라 수정하지 않았다.
- 다음 작업: 감시 도구 보완 여부를 사용자에게 확인한 뒤 Phase 4를 커밋하고 실제 매물로 인수 검증한다.

### 2026-12-29 01:25 KST · Codex · 당일 작업 종료 조건 기록

- 상태: 완료
- 요청: “오늘 작업 마무리 하자” 요청 시 감시 중지와 당일 기록을 남기고 종료하는 규칙 추가
- 한 일: 다음 세션에도 적용할 종료 조건을 공동 작업 규칙에 기록했다. [상세](PROGRESS.md)
- 변경 파일: `AGENTS.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 감시 중지와 규칙 기록을 확인했다. 문서 변경이므로 전체 테스트는 미실행.
- Git: 미커밋
- 남은 문제: 실제 종료 요청에서 규칙 적용은 미실행.
- 다음 작업: 이번 요청은 조건 추가이므로 감시를 재개한다.

### 2026-12-29 01:23 KST · Codex · Claude 작업 감시 도구 독립 검증

- 상태: 완료
- 요청: Claude 작업 감시를 즉시 시작하고 감지된 작업 검증
- 한 일: Claude 01:21 항목을 감지하고 감시 도구, 회귀 테스트 및 기존 비교 결과를 확인했다. [상세](PROGRESS.md)
- 변경 파일: `docs/WORKLOG.md`, `docs/PROGRESS.md`
- 검증: 전체 70개 통과. SQLite 사본과 기존 비교 JSON 통과. 승인 대기 오탐과 안정화 전 즉시 확인 누락을 재현했다. 실매물·외부 API 실조회와 실제 동시 편집은 미실행.
- Git: 미커밋
- 남은 문제: 감시 도구의 완료 상태 판정 및 즉시 확인, 관리비 관측일과 원본 간 근거 연결.
- 다음 작업: Claude 감시를 재개한다. 코드 수정은 사용자 결정 후 진행한다.

### 2026-12-29 01:21 KST · Claude · 상호 검증 감시 도구 추가와 Codex 01:18 검토 확인
- 상태: 완료
- 요청: 상대 작업이 끝나면 자동 검증하도록 이 대화의 감시와 Codex용 프롬프트 준비
- 한 일: 두 작업자가 함께 쓰는 감시 도구를 추가하고 Codex의 관리비 근거 지적을 재현했다. [상세](PROGRESS.md)
- 변경 파일: `tools/watch_worklog.py`, `tests/test_watch_worklog.py`, `docs/WORKLOG.md`, `docs/PROGRESS.md`
- 검증: 전체 테스트 70개 통과. Codex 앱에서 감시를 유지하는 동작은 미확인.
- Git: 미커밋. 마지막 커밋은 `2f83d23`이다.
- 남은 문제: `reviewed_on`과 `observed_on`이 보관 자료와 연결되지 않은 직접 입력값이다.
- 다음 작업: 관리비 확인일을 해시로 연결된 검토 파일에서만 읽도록 고칠지 사용자에게 확인한다.

### 2026-12-29 01:18 KST · Codex · Claude의 취소 복원·관리비 근거 보완 검토

- 상태: 완료
- 요청: Claude 수정 사항 독립 검토. Claude 작업 완료 후 자동 검증 가능 여부 확인.
- 한 일: 취소 복원·근거 파일 오류 처리를 확인했고 표본 전체 날짜만으로 관리비의 공개 시점을 앞당길 수 있는 사례를 재현했다. [상세](PROGRESS.md)
- 변경 파일: `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 69개 통과. 운영 표본 오프라인 재생과 SQLite 사본 검증 통과. 실매물 등록 및 API 실조회는 미실행.
- Git: 미커밋
- 남은 문제: 관리비 항목과 직접 연결된 관측일 근거가 없을 때 표본 전체 날짜로 대체하는 동작.
- 다음 작업: 항목별 날짜 근거를 검증하도록 보완한 다음 Phase 4 커밋을 재검토한다. 순차 자동 검증 연결은 별도 작업으로 진행한다.

### 2026-12-29 01:15 KST · Claude · 매물 취소 복원과 관리비 공개 근거 보완
- 상태: 완료
- 요청: 직전 검토의 보완 3건 진행
- 한 일: 취소 건너뜀 안내와 복원 명령, 확인한 날 기준의 관리비 사용, 공개일 근거 파일 오류 알림을 추가했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/batch.py`, `src/pdis/housing/manual_listings.py`, `src/pdis/housing/cost_comparison.py`, `tests/test_manual_listings.py`, `README.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: `NUL` 입력에서 전체 테스트 69개 통과. 운영 DB 사본과 실제 표본으로 확인했고 운영 DB와 로컬 표본 목록은 변경하지 않았다. 실제 매물·API 실조회는 미실행.
- Git: 미커밋. 마지막 커밋은 `2f83d23`이며 Phase 4 변경 전체가 미커밋이다.
- 남은 문제: 보관된 국토부 자료가 2026년 10월 31일까지라 최근 매물의 전세가율은 미확인이다. `reviewed_on`은 자료를 실제로 확인한 날로만 적어야 한다.
- 다음 작업: 사용자 커밋 이후 실제 매물 CSV와 최신 국토부 자료로 인수 검증한다. Phase 5는 별도 승인 후 시작한다.

### 2026-12-29 01:10 KST · Claude · Codex의 매물 취소·공개일 수정 검토
- 상태: 완료
- 요청: Codex가 수정한 내용 검토
- 한 일: 변경 코드와 근거 연결을 확인하고 격리 실행으로 부작용을 점검했다. 보완 3건을 기록했다. [상세](PROGRESS.md). 코드는 수정하지 않았다.
- 변경 파일: `docs/WORKLOG.md`, `docs/PROGRESS.md`
- 검증: 전체 테스트 67개 통과, Phase 3 비교 결과 동일, 운영 DB 미변경. 실제 매물·API 실조회는 미실행.
- Git: 미커밋. 마지막 커밋은 `2f83d23`이다. 저장된 자료를 훼손하는 문제는 없어 현재 상태의 커밋은 가능하다.
- 남은 문제: 취소 복원과 안내, 공개일을 모르는 관리비의 확인일 근거, 근거 파일 변조 알림.
- 다음 작업: 보완 진행 여부를 사용자에게 확인한다. 실제 매물 인수 검증 전에 처리하는 것을 권한다.

### 2026-12-29 00:53 KST · Codex · Phase 4 매물 취소와 관리비 공개일 수정

- 상태: 완료
- 요청: 동일 CSV 재등록 시 취소 유지, 매물 확인일 기준 관리비 공개 근거 적용 및 커밋 판단
- 한 일: 취소 행의 재등록을 막고 확인일까지 공개일이 확인된 관리비만 사용한다. 로컬 표본의 부천 9월분 공개일 근거를 연결했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/housing/manual_listings.py`, `src/pdis/housing/cost_comparison.py`, `tests/test_manual_listings.py`, `README.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`, 로컬 `data/market_samples/2026-08_to_10/listing-references.json`
- 검증: 관련 17개와 전체 67개 통과. 격리 CLI에서 취소 재등록, 공개일 전·당일·후, 공개일 근거 누락 및 Phase 3 비교 결과를 검증했다. 실제 매물 등록과 외부 API 실조회는 미실행.
- Git: 미커밋
- 남은 문제: 광명과 부천 일부 발생월의 관리비 공개일 근거가 없다.
- 다음 작업: 사용자 커밋 이후 실매물과 최신 자료로 인수 검증한다. Phase 5는 별도 승인 후 시작한다.

### 2026-12-29 00:48 KST · Codex · Claude Phase 4 수정 검토

- 상태: 완료
- 요청: Claude 수정 사항 확인 및 Phase 4 커밋 가능 여부 판단
- 한 일: 전체 회귀와 격리 CLI 검증을 실행했다. 취소 매물의 재등록과 관리비 공개일 검증 문제 두 건을 재현했다. [상세](PROGRESS.md)
- 변경 파일: `docs/WORKLOG.md`, `docs/PROGRESS.md`
- 검증: `python -m unittest discover -s tests` 66개 통과. 운영 표본 두 종류 오프라인 재생 및 DB 사본 v5 마이그레이션 통과. 실매물 등록과 외부 API 실조회는 미실행.
- Git: 미커밋
- 남은 문제: 동일 CSV 재실행 시 취소 상태 복원, 매물 확인일 이후 공개된 관리비 사용.
- 다음 작업: 두 재현 사례를 회귀 테스트에 추가하고 수정한 뒤 Phase 4 커밋을 재검토한다.

### 2026-12-29 00:34 KST · Claude · Phase 4 매물 문제 수정과 조건 표시
- 상태: 완료
- 요청: 직전 검토에서 찾은 문제 수정
- 한 일: 검토 항목 5건과 `--compare-costs`의 단지별 조회 범위를 고치고 면적·보증금·전세가율 조건 표시를 추가했다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/batch.py`, `src/pdis/housing/cost_comparison.py`, `src/pdis/housing/manual_listings.py`, `src/pdis/housing/listing_conditions.py`, `src/pdis/storage/migration_5.sql`, `tests/test_cost_comparison.py`, `tests/test_manual_listings.py`, `README.md`, `docs/DATABASE_SCHEMA.md`, `docs/DECISIONS.md`, `docs/ROADMAP.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: `NUL` 입력에서 전체 테스트 66개 통과. 운영 DB 사본과 실제 표본으로 확인했고 운영 DB는 변경하지 않았다. 실제 매물·API 실조회는 미실행.
- Git: 미커밋. 마지막 커밋은 `2f83d23`이며 Phase 4 변경 전체가 미커밋이다.
- 남은 문제: 보관된 국토부 자료가 2026년 10월 31일까지다. 역 도보·주차·권리관계·반환보증 근거가 없어 매물을 적합으로 표시하지 않는다.
- 다음 작업: 사용자에게 실제 매물 CSV와 최신 국토부 매매·전월세 CSV를 받아 인수 검증한다. Phase 5는 별도 승인 후 시작한다.

### 2026-12-29 00:30 KST · Claude · Phase 4 수기 매물 기능 검토
- 상태: 완료
- 요청: Codex가 작업한 영역 검토
- 한 일: 매물 등록·조회 코드와 마이그레이션을 검토하고 운영 DB 사본에서 실행했다. 수정이 필요한 동작 5건과 미구현 조건을 기록했다. [상세](PROGRESS.md). 코드는 수정하지 않았다.
- 변경 파일: `docs/WORKLOG.md`, `docs/PROGRESS.md`
- 검증: 전체 테스트 60개 통과. 격리 실행으로 각 동작을 재현했다. 실제 매물·API·플랫폼 실조회는 미실행.
- Git: 미커밋. 마지막 커밋은 `2f83d23`이며 Phase 4 변경 전체가 미커밋이다.
- 남은 문제: 위 검토 항목과 `--compare-costs`의 단지별 조회 범위.
- 다음 작업: 수정 진행 여부를 사용자에게 확인한다. 실제 매물을 등록하기 전에 1~3번을 먼저 고친다.

### 2026-12-28 11:52 KST · Codex · Phase 4 수기 매물 등록과 근거 비교
- 상태: 완료
- 요청: Phase 4를 가능한 범위까지 진행
- 한 일: 수기 매물 등록·지역 조회와 공식 보관 자료 비교를 구현했다. 매매 조회 기간은 확인한 단지 범위만 인정한다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/batch.py`, `src/pdis/housing/manual_listings.py`, `src/pdis/housing/cost_comparison.py`, `src/pdis/storage/database.py`, `src/pdis/storage/migration_5.sql`, `tests/test_manual_listings.py`, `README.md`, `docs/DECISIONS.md`, `docs/ROADMAP.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: 전체 60개 통과. 공식 보관 자료·합성 매물 3행, CLI·오프라인 재생, SQLite 마이그레이션과 원본 무결성을 확인했다. 실제 매물·API·플랫폼 실조회는 미실행.
- Git: 미커밋. 직전 Phase 3는 `2f83d23`에 반영됐다.
- 남은 문제: 사용자 실제 매물 인수 검증, 승인된 자동 매물 제공 경로, 기존 Phase 3 명령의 단지별 조회 범위 보완.
- 다음 작업: 사용자의 부천·광명 매물 CSV를 확보하면 오프라인 인수 검증을 진행한다. Phase 5는 별도 승인 후 시작한다.

### 2026-12-28 11:45 KST · Codex · Claude의 주거비 비교 보완 검토
- 상태: 완료
- 요청: Claude가 작업한 내용 확인
- 한 일: 인계와 실제 변경을 대조하고 회귀 테스트와 보관 표본을 재현했다. 매매 조회 기간 근거의 단지 범위 문제를 합성 사례로 재현했다. [상세 검증](PROGRESS.md)
- 변경 파일: `docs/WORKLOG.md`, `docs/PROGRESS.md`
- 검증: Windows `NUL` 입력 전체 57개 통과. 운영 표본 두 개의 격리 재생과 SQLite 검증 완료. API 실조회와 실제 Windows OCR은 미실행.
- Git: 미커밋. 마지막 커밋은 `cc17029`다.
- 남은 문제: 단지 지정 매매 CSV가 같은 법정동 내 다른 단지의 조회 기간 근거로 인정될 수 있다. K-apt 발생월은 계속 수기 확인이 필요하다.
- 다음 작업: 승인되면 매매 CSV의 조회 범위를 단지까지 구분하고 같은 법정동의 두 단지를 섞는 회귀 테스트를 추가한다. Phase 4는 별도 시작 승인 대기다.

### 2026-12-28 11:35 KST · Claude · 주거비 비교 보완 3건
- 상태: 완료
- 요청: Phase 3 마감 검토에서 나온 보완 진행
- 한 일: 매매 자료의 조회 기간 확인, 관리비 입력값 대조, `--compare-costs` 회귀 테스트를 추가했다. 빠진 후속 과제와 Phase 3 종료 범위를 문서에 넣었다. [상세](PROGRESS.md)
- 변경 파일: `src/pdis/housing/cost_comparison.py`, `tests/test_cost_comparison.py`, `README.md`, `docs/DECISIONS.md`, `docs/ROADMAP.md`, `docs/PROGRESS.md`, `docs/WORKLOG.md`
- 검증: `NUL` 입력에서 전체 테스트 57개 통과. 격리 저장소에서 두 운영 표본의 결과가 기존과 동일. 운영 데이터는 변경하지 않았다. API 실조회와 Windows OCR은 미실행.
- Git: 미커밋. 마지막 커밋은 `cc17029`다.
- 남은 문제: K-apt CSV에 발생월이 없어 `management_month`는 사람이 확인해야 한다. `sale_reference`를 직접 호출할 때는 `coverage`를 넘겨야 비율이 계산된다.
- 다음 작업: Phase 4 계획과 후속 과제 1번(면적·보증금·전세가율 기준)의 포함 여부를 사용자에게 승인받는다.

### 2026-12-28 11:29 KST · Claude · Phase 3 마감 검토
- 상태: 완료
- 요청: Codex가 마감한 Phase 3에 더 필요한 부분이 있는지 검토
- 한 일: 비교 코드, 표본 결과, 요구사항을 대조했다. 표본 수치는 정확하며 코드 보완 3건과 후속 과제 누락을 확인했다. [검토 결과](PROGRESS.md). 코드는 수정하지 않았다.
- 변경 파일: `docs/WORKLOG.md`, `docs/PROGRESS.md`
- 검증: 격리 재생 2회 결과 동일, 관리비 96개 값 일치, 원본 변조 감지, `NUL` 입력에서 전체 테스트 52개 통과. API 실조회와 Windows OCR은 미실행.
- Git: 미커밋. 마지막 커밋은 `cc17029`다.
- 남은 문제: 비교 명령의 회귀 테스트, 매매 자료 기간 확인, 관리비 입력값 대조가 없다. 후속 과제의 담당 Phase가 정해지지 않았고 `DECISIONS.md`에 Phase 3 종료 범위가 없다.
- 다음 작업: 보완 3건의 진행 여부를 사용자에게 확인한다. 승인되면 Phase 4보다 먼저 처리한다.

### 2026-12-28 09:59 KST · Codex · 부천·광명 표본 범위로 Phase 3 마감
- 상태: 완료
- 요청: Phase 3 표본 검증 마감, 남은 과제 기록, Phase 4 시작 전 계획과 승인 요청
- 한 일: 승인된 표본 범위의 마감을 기록하고 Phase 4 검토안을 작성했다. [마감 검증](PROGRESS.md) · [Phase 4 검토안](ROADMAP.md#phase-4-계획--승인-대기)
- 변경 파일: `docs/WORKLOG.md`, `docs/PROGRESS.md`, `docs/ROADMAP.md`
- 검증: 전체 회귀 테스트 52개 통과. CLI 오프라인 재생과 SQLite 원본 검증 완료. 실제 API와 Windows OCR 재실행은 미실행.
- Git: 미커밋. 마지막 커밋은 `cc17029`다.
- 남은 문제: 관리비 API 월 기준 일반화와 실제 세대 부과액, 보증금 안전성, 개인 재무·통근 평가.
- 다음 작업: Phase 4 계획의 사용자 승인을 확인한다. 승인되면 부천·광명 수기 매물 등록과 근거 비교부터 시작한다.

### 2026-12-28 09:57 KST · Codex · Claude의 스캔 PDF 회귀 테스트 결과 재확인
- 상태: 완료
- 요청: Claude가 실행한 테스트 결과를 확인
- 한 일: 최신 인계와 미커밋 테스트 변경을 대조하고 두 입력 환경에서 독립적으로 재실행했다. [상세 검증](PROGRESS.md)
- 변경 파일: `docs/WORKLOG.md`, `docs/PROGRESS.md`
- 검증: `python -m unittest discover -s tests` 두 환경에서 각각 52개 통과, 실패 0개. 실제 Windows OCR과 API 실조회는 미실행.
- Git: 미커밋. 마지막 커밋은 `cc17029`다.
- 남은 문제: 이번 테스트 재확인에서 발견한 실패는 없음.
- 다음 작업: Phase 3 표본 범위의 인수 여부를 확인한다. Phase 4는 별도 승인 후 시작한다.

### 2026-12-28 09:56 KST · Claude · 입력 환경에 따라 실패하던 스캔 PDF 테스트 수정
- 상태: 완료
- 요청: 직전 기록의 실패 테스트 2개 수정
- 한 일: 비대화형 실행을 검증하는 두 테스트가 실제 표준 입력 대신 비대화형 입력을 명시하도록 바꿨다. 제품 코드와 검증 조건은 그대로다.
- 변경 파일: `tests/test_pdf_inbox.py`, `docs/WORKLOG.md`, `docs/PROGRESS.md`
- 검증: `python -m unittest discover -s tests`를 `NUL` 입력과 파이프 입력으로 실행해 각각 52개 모두 통과했다.
- Git: 미커밋. 마지막 커밋은 `cc17029`다.
- 남은 문제: 없음
- 다음 작업: 현재 미커밋 변경의 커밋 여부와 Phase 3 표본 검증 범위 인수, Phase 4 시작 여부를 사용자에게 확인한다.

### 2026-12-28 09:54 KST · Claude · Codex 작업 확인과 공동 작업 기록 추가
- 상태: 완료
- 요청: Codex의 작업 확인, 기존 규칙 준수, 순차 협업용 기록 파일 추가, Codex용 프롬프트 작성
- 한 일: 진행 기록과 미커밋 코드 변경을 확인했다. 이 파일을 만들고 `AGENTS.md`에 공동 작업 규칙을 추가했다. 기능 코드는 변경하지 않았다.
- 변경 파일: `docs/WORKLOG.md`, `AGENTS.md`, `docs/PROGRESS.md`
- 검증: 전체 테스트 52개는 표준 입력을 파이프로 연결하면 모두 통과하고, `NUL`로 연결하면 2개가 실패했다. 비교 JSON의 거래 33행·관리비 참고값 24행이 기록과 일치했다. 운영 DB 무결성·외래 키와 원본 248개의 SHA-256이 정상이다. API 실조회와 실제 OCR은 실행하지 않았다.
- Git: 미커밋. Codex의 OCR 승인과 Phase 3 변경도 마지막 커밋 `cc17029` 이후 미커밋 상태다.
- 남은 문제: Windows에서 `NUL`의 `isatty()`가 참이라 `tests/test_pdf_inbox.py`의 스캔 PDF 테스트 2개가 대화형 경로로 들어간다. 요청 범위 밖이라 수정하지 않았다. 파이프 입력으로 실행하면 피할 수 있다.
- 다음 작업: Phase 3 표본 검증 범위의 인수와 Phase 4 시작 여부를 사용자에게 승인받는다. 그 전에 현재 미커밋 변경의 커밋 여부를 확인한다.
