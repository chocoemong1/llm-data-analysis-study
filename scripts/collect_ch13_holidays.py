"""Download the Yongin public holiday file via the portal's normal file flow."""
from argparse import ArgumentParser
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
import sys

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.ch13_holidays import build_collection_metadata, save_metadata_snapshot

BASE = "https://www.data.go.kr"
SOURCE = BASE + "/data/15135966/fileData.do"
DATASET = ("15135966", "uddi:3957bad6-8576-416e-8850-f33548c3ef16")
TERMS = "이용허락범위 제한 없음 (공공데이터포털)"


def collect():
    folder = ROOT / "data/external"
    with requests.Session() as session:
        session.headers.update({"Referer": SOURCE, "X-Requested-With": "XMLHttpRequest"})
        page = session.get(SOURCE, timeout=(3, 15), allow_redirects=False)
        if page.status_code != 200 or TERMS.split(" (")[0] not in page.text:
            raise RuntimeError("현재 이용조건 확인 필요")
        status = session.post(BASE + "/tcs/dss/selectFileDataDownload.do", data={
            "publicDataPk": DATASET[0], "publicDataDetailPk": DATASET[1],
            "atchFileId": "", "fileDetailSn": "1", "publicDataTyCode": "PR0051",
        }, timeout=(3, 15), allow_redirects=False)
        if status.status_code != 200 or status.json().get("status") is not True:
            raise RuntimeError("공식 파일 상세 확인 실패")
        info = status.json()
        params = dict(atchFileId=info["atchFileId"], fileDetailSn=info["fileDetailSn"])
        gate = session.post(BASE + "/cmm/cmm/check-limit.json", data=params,
                            timeout=(3, 15), allow_redirects=False)
        if gate.status_code != 200 or gate.json().get("needCaptcha") is not False:
            raise RuntimeError("포털 다운로드 제한으로 실행 보류")
        url = BASE + "/cmm/cmm/fileDownload.do"
        with session.get(url, params={**params, "dataNm": "경기도 용인시_용인시 빅데이터 플랫폼 공휴일 정보"},
                         timeout=(3, 15), stream=True, allow_redirects=False) as response:
            content_type = response.headers.get("Content-Type", "").split(";")[0]
            if response.status_code != 200 or content_type not in {"application/octet-stream", "text/csv"}:
                raise RuntimeError("정상 CSV 파일 응답을 받지 못했습니다")
            data = response.raw.read(100_001, decode_content=True)
    if not 0 < len(data) <= 100_000:
        raise ValueError("파일 크기 기준 초과 또는 빈 응답")
    frame = pd.read_csv(BytesIO(data), encoding="cp949", dtype=str)
    required = {"종류", "명칭", "날짜", "공공기관 휴일여부", "데이터기준일자"}
    if not required.issubset(frame) or frame.empty or frame["데이터기준일자"].nunique() != 1:
        raise ValueError("공식 CSV 스키마 또는 기준일 확인 실패")
    now = datetime.now(timezone.utc)
    stem = f"yongin_holidays_{now:%Y%m%dT%H%M%S%fZ}"
    raw = folder / "raw" / (stem + ".csv")
    metadata_file = folder / "metadata" / (stem + ".json")
    raw.parent.mkdir(parents=True, exist_ok=True)
    with raw.open("xb") as snapshot:
        snapshot.write(data)
    metadata = build_collection_metadata(
        provider="경기도 용인시", source_url=SOURCE, collection_method="official public file",
        data_reference_date=frame["데이터기준일자"].iloc[0], request_scope="공식 CSV 첨부 파일 1개",
        license_or_terms=TERMS, raw_path=raw, policy_confirmed=True,
    )
    metadata.update(raw_path=str(raw.relative_to(ROOT)), collected_at_utc=now.isoformat(),
                    processed_path="data/external/processed/yongin_holidays_monthly.csv",
                    http_status=200, content_type=content_type, encoding="cp949",
                    download_url=url, request_count=4, pagination="not applicable",
                    access_scope="public", redistribution_allowed=True,
                    retention="실습 증빙으로 보관. 정책 변경 시 재검토",
                    sensitive_content_reviewed=True, execution_status="EXECUTED")
    save_metadata_snapshot(metadata, metadata_file)
    print(metadata_file.relative_to(ROOT))


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--collect-official-file", action="store_true")
    if parser.parse_args().collect_official_file:
        collect()
    else:
        print("SKIPPED: --collect-official-file로 공식 파일 1건 수집을 명시")
