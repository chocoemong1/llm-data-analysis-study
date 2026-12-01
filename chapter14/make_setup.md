# Make 연결 및 검증

## 공식 문서

- [NAVER 검색어 트렌드](https://api.ncloud-docs.com/docs/naver-api-hub-search-trend)
- [한국관광공사 지역별 관광 수요 강도](https://www.data.go.kr/data/15151868/openapi.do)
- [NAVER 지역 검색](https://api.ncloud-docs.com/docs/naver-api-hub-search-local)
- [Supabase 키와 역할](https://supabase.com/docs/guides/getting-started/api-keys)
- [NAVER Maps](https://navermaps.github.io/maps.js.ncp/docs/)

## 14-1. 수집과 보고 메일

1. Make의 스케줄을 끈 상태에서 NAVER Trend와 관광 API를 각각 실행합니다. 아래 HTTP 1~3 계약을 사용합니다. 관광 응답의 `response.header.resultCode`와 `body.totalCount`를 확인하고, Trend의 `results`에 상대지수가 있는지 확인합니다.
2. 지역과 기간을 제한해 검증한 집계값을 Gemini 모듈에 전달합니다. 입력에 없는 수치나 원인을 추가하지 않게 하고, Trend의 ratio를 실제 검색 건수로 바꾸지 않는지 검토합니다.
3. Gmail의 수신자 및 발송 계정은 사용자가 등록합니다. 수동으로 `Run once`를 실행한 후 실제 수신함까지 확인하고 일정 활성화를 결정합니다.

## 14-2. 4 HTTP와 INSERT 1회

| 순서 | Method / URL | 매핑 |
|---|---|---|
| 1 NAVER Trend | POST `https://naverapihub.apigw.ntruss.com/search-trend/v1/search` | 두 NAVER 인증 헤더, Content-Type JSON. `startDate`, `endDate`, `timeUnit=month`, 여행·축제·캠핑·맛집 `keywordGroups`. |
| 2 체류 | GET `https://apis.data.go.kr/B551011/AreaTarDemDsService/areaTarSjrnDsList` | `tarSjrnDsIxCd=21` 및 공통 관광 파라미터. |
| 3 소비 | GET `https://apis.data.go.kr/B551011/AreaTarDemDsService/areaTarExpDsList` | `tarExpDsIxCd=22` 및 같은 기준월과 지역의 관광 파라미터. |
| 4 NAVER Local | GET `https://naverapihub.apigw.ntruss.com/search/v1/local` | 두 NAVER 인증 헤더, `query=서울 관광지`, `display=5`, `start=1`, `sort=comment`, `format=json`. |
| 5 Supabase | Create a Row → `raw_api_data` | 네 원문 문자열을 각각 `naver_trend_raw`, `tourism_demand_raw`, `tourism_consumption_raw`, `naver_local_raw`에 1:1 매핑. `source=BATCH_RAW`. |

NAVER 헤더는 `X-NCP-APIGW-API-KEY-ID`와 `X-NCP-APIGW-API-KEY`입니다. 관광 공통 파라미터는 `serviceKey`, `MobileOS=ETC`, `MobileApp=Chapter14`, `baseYm`(공개 확인 값), `areaCd=11`, `pageNo=1`, `numOfRows=100`, `_type=json`입니다. 네 모듈은 `Parse response=No`로 둡니다. 비밀 값과 서비스 키는 Make 연결 내부에 저장합니다.

모듈별 `Run this module only` 성공 후 전체 `Run once`를 실행합니다. 최종 상태는 HTTP 모듈의 성공이나 INSERT 당시 메시지와 별도로 아래 쿼리로 검증합니다.

~~~sql
select r.id, r.process_status, r.error_message,
       c.trend_rows, c.tourism_rows, c.place_rows
from public.raw_api_data r
join public.collection_runs c using(run_id)
order by r.id desc
limit 5;
~~~

최신 배치가 `PROCESSED`이며 Trend 1건 이상, 관광 26건, 장소 1~5건을 확인합니다. 같은 월·지역의 체류와 소비가 모두 채워졌는지, `mapx`가 경도, `mapy`가 위도인지 확인합니다. AI 요약은 필요하면 별도의 Make 시나리오에서 정제 데이터로 작성해 `ai_region_analysis`에 저장합니다. 대시보드는 저장된 요약과 조회용 지표만 읽습니다.
