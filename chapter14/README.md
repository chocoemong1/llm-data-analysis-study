# Chapter 14. 관광 데이터 자동화 및 대시보드

[14-1 Python·Make 실습](https://blog.naver.com/dev-dog/224442260778) · [14-2 DB·대시보드 실습](https://blog.naver.com/dev-dog/224443718926) · [실행 결과 Notebook](chapter14.ipynb)

## 14-1. Python 보고서

저장소 루트에서 기존 수업용 Python 환경으로 실행합니다. 기본 실행은 합성 테스트 입력을 사용합니다.

~~~sh
python chapter14/run_pipeline.py
python chapter14/run_pipeline.py --out chapter14/local_runs/replay
~~~

실제 수집은 NAVER 검색 트렌드 서비스를 활성화하고, 공공데이터포털에서 한국관광공사 관광수요 강도 API 활용 승인을 받은 다음 진행합니다. 지역 검색 서비스는 14-2의 Make에서 사용합니다. 환경변수 이름은 [예시](.env.example)에 있습니다. 예시 파일의 필요한 변수는 실행 환경에 주입합니다. 관광 기준월에는 포털에서 공개를 확인한 YYYYMM을 지정합니다.

~~~sh
python chapter14/run_pipeline.py --live --out chapter14/local_runs/live
python chapter14/run_pipeline.py --live --llm-draft --out chapter14/local_runs/live
~~~

두 번째 명령은 선택 사항입니다. Gemini 요약은 검증된 집계만 입력으로 받습니다. [Gemini API 문서](https://ai.google.dev/api/generate-content)에서 모델을 확인하고, 결과의 숫자·인과 표현을 원 집계와 대조한 뒤 사용합니다. PDF는 Python 검증값으로 생성합니다. 한글 폰트 파일을 `CH14_KOREAN_FONT`로 지정할 수 있습니다.

Windows에서는 [run_pipeline.bat](run_pipeline.bat)을 작업 스케줄러에 연결합니다. Linux는 배포 환경의 비밀 설정과 독립 작업 경로를 확인한 뒤 systemd 사용자 타이머로 등록할 수 있습니다. 예시 일정의 문법은 `systemd-analyze calendar '*-*-* 06:00:00 Asia/Seoul'`로 확인했습니다. 서버에서 실제 타이머를 활성화할 때는 실데이터 수동 실행과 검증을 먼저 끝냅니다.

## 14-1 Make 및 14-2 수집 연결

[Make·Supabase 연결표](make_setup.md)에 네 요청의 URL, 파라미터, 환경변수와 검증 순서를 정리했습니다. 14-1은 검증된 수치를 요약해 메일로 전달하는 흐름입니다. 14-2는 Make의 원문 네 개를 DB 한 행에 저장하고 Trigger가 가공합니다.

Make에 두 시나리오를 비활성 상태로 저장했습니다. 14-1은 HTTP 3개·Gemini·Gmail 모듈을 배치했습니다. 14-2는 HTTP 4개 및 Supabase `Create a Row` 모듈을 구성하고, 다시 불러온 설정에서 `raw_api_data` 원문 필드 4개와 `source=BATCH_RAW` 매핑을 확인했습니다.

## 14-2. PostgreSQL 및 Next.js

1. Supabase의 새 실습 프로젝트에서 [스키마 SQL](supabase/001_tourism.sql)과 [서울 지역 기준표](supabase/002_seoul_regions.sql)를 실행합니다. `regions`를 먼저 적재한 뒤 `tourism_demand`와 `local_places`에는 출처를 검증한 실데이터를 적재합니다. 장소에는 고유 `place_key`와 서울권 좌표가 필요합니다.
2. Make에서 4개 HTTP의 원문 응답을 `raw_api_data`에 한 번 INSERT합니다. `collection_runs`의 `PROCESSED`와 관광 26건, 저장된 장소 1~5건을 확인합니다. Trigger는 기준월·지역이 일치하는 체류와 소비 응답을 연결합니다. 변환 실패 시 가공 행을 되돌리고 `ERROR`를 기록합니다.
3. `chapter14/dashboard`의 [환경변수 예시](dashboard/.env.example)대로 설정합니다. Publishable Key로 정제 테이블만 조회합니다. NAVER Maps 웹 서비스 URL 허용 목록에는 사용하는 로컬 및 Vercel 도메인을 각각 등록합니다.
4. Vercel에 이 저장소를 연결할 때 Root Directory를 `chapter14/dashboard`로 선택합니다. 환경변수 입력 후 Preview에서 데이터·지도·Marker·차트를 확인합니다. CLI로 확인할 경우 같은 프로젝트에 `vercel link`를 실행하고 `vercel deploy`로 Preview를 먼저 확인합니다. 검증 완료 후 `vercel deploy --prod`를 사용할 수 있습니다.

로컬 검증은 Supabase와 같은 역할을 만든 격리 PostgreSQL 18에서 실행했습니다. [DB 검증 스크립트](validate_database.py)는 새 실습용 DB에서만 실행합니다. Supabase 설정 없이 Next.js를 실행하면 합성 데이터, 좌표 배치, 차트가 표시됩니다.

2026-12-01 무료 Supabase 프로젝트에 스키마를 적용했습니다. 호스팅 DB에서 합성 테스트 배치를 처리해 관심도 40건, 관광 지표 26건, 장소 3건과 오류 배치의 원자적 롤백을 확인했습니다. 테스트 트랜잭션을 되돌린 뒤 원문 테이블은 0행이었고, 7개 테이블의 RLS 활성화와 공용 조회 제한을 확인했습니다. 로컬 Next.js에서 호스팅 DB를 읽어 빈 데이터 상태를 표시했습니다. [Data API 검증 로그](evidence/supabase_api.log)

서울시와 25개 자치구 기준 데이터를 등록한 뒤 공개 Data API에서 26건을 모두 확인했습니다. NAVER Cloud 이메일 인증은 완료했으며 실명 인증 절차가 남아 있습니다. 공공데이터포털도 본인 인증을 요구합니다. 한국관광 데이터랩의 공식 다운로드는 데이터랩 회원 연동과 추가 회원정보 입력을 요구합니다. 14-1의 Gemini·Gmail 연결, NAVER Maps 인증, Vercel 계정 확인과 Preview 배포도 남아 있습니다.

[Python 결과 PDF](evidence/tourism_trend_report.pdf) · [Next.js 브라우저 화면](images/dashboard_desktop.png) · [DB 테스트 로그](evidence/database.log)
