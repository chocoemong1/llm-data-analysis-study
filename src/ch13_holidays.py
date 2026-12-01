"""Reproducible, offline review helpers for the Chapter 13 holiday case."""
from datetime import datetime, timezone
import hashlib
import json
import os

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


def build_http_session(total_retries=3, backoff_factor=0.5):
    session = requests.Session()
    retry = Retry(total=total_retries, backoff_factor=backoff_factor,
                  allowed_methods=("GET",), status_forcelist=(429, 500, 502, 503, 504),
                  respect_retry_after_header=True)
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_collection_metadata(*, raw_path, **fields):
    return {**fields, "raw_path": str(raw_path), "sha256": sha256_file(raw_path),
            "collected_at_utc": datetime.now(timezone.utc).isoformat()}


def save_metadata_snapshot(metadata, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as file:
        json.dump(metadata, file, ensure_ascii=False, indent=2)


def validate_external_dataframe(df, *, key_columns, date_columns):
    if key_columns not in df or date_columns not in df:
        raise ValueError("CSV key/date column missing")
    values = {
        "empty_dataset": int(df.empty),
        "duplicate_rows": int(df.duplicated().sum()),
        "missing_values": int(df.isna().sum().sum()),
        "missing_day_keys": int(df[key_columns].isna().sum()),
        "duplicate_day_keys": int(df[key_columns].duplicated().sum()),
        "invalid_dates": int(pd.to_datetime(df[date_columns], format="%Y-%m-%d", errors="coerce").isna().sum()),
    }
    return pd.DataFrame([
        {"check_item": name, "value": value, "status": "PASS" if value == 0 else "FAIL"}
        for name, value in values.items()
    ])


def merge_external_data(internal_df, external_df, *, on, how, validate):
    if internal_df[on].isna().any() or external_df[on].isna().any():
        raise ValueError("Missing month key")
    right_dupes = int(external_df[on].duplicated().sum())
    joined = internal_df.merge(external_df, on=on, how=how, validate=validate, indicator=True)
    left_only = int(joined["_merge"].eq("left_only").sum())
    both = int(joined["_merge"].eq("both").sum())
    assert len(joined) == len(internal_df)
    check = {
        "join_key": on, "how": how, "validate": validate,
        "right_key_duplicate_count": right_dupes,
        "before_rows": len(internal_df), "after_rows": len(joined),
        "row_count_preserved": True, "left_only_count": left_only, "both_count": both,
        "status": "WARN" if left_only else "PASS",
    }
    return joined.drop(columns="_merge"), pd.DataFrame([check])


def run_external_data_collection_setup(root):
    """Create review records without contacting any external service."""
    report = root / "reports"
    report.mkdir(exist_ok=True)
    flags = ["RUN_PUBLIC_API", "RUN_NAVER_API", "RUN_CRAWLING_EXAMPLE", "POLICY_CONFIRMED"]
    gate = pd.DataFrame({"flag": flags, "default": False, "status": "SAFE_DEFAULT"})
    secret_rows = []
    for key in ["PUBLIC_DATA_API_KEY", "NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET"]:
        value = os.getenv(key, "").strip()
        placeholder = value.casefold() in {"your_api_key", "replace_me", "example", "your_client_id", "your_client_secret"}
        state = "MISSING" if not value else "PLACEHOLDER" if placeholder else "CONFIGURED"
        secret_rows.append({"env_key": key, "state": state, "configured": state == "CONFIGURED",
                            "value_exposed": False})
    statuses = pd.DataFrame(secret_rows)
    rows = {
        "network_execution_gate": gate,
        "env_key_status": statuses,
        "external_data_plan": pd.DataFrame([{
            "question": "월별 휴일 수와 완료 주문 상세 금액의 관계", "provider": "경기도 용인시",
            "collection_enabled": False, "scope": "공식 CSV 첨부 파일 1개", "join_key": "order_month",
        }]),
        "collection_method_summary": pd.DataFrame([{
            "selected": "official public file", "api_used": False, "html_scraping_used": False,
            "reason": "공식 CSV, 공개 다운로드, 인증 불필요",
        }]),
        "external_integration_plan": pd.DataFrame([{
            "left_grain": "완료 주문 월별 합계", "right_grain": "해당 년도 월별 공공기관 휴일 수",
            "key": "order_month", "validate": "one_to_one", "unmatched": "NA",
        }]),
        "external_data_checklist": pd.DataFrame({"review": [
            "출처와 이용조건", "최소 수집 범위", "원본 해시", "기준일과 수집시각",
            "날짜·중복·결측 검증", "병합 전후 행 수", "대표성과 인과 한계",
        ]}),
        "external_data_log": pd.DataFrame([{"execution_status": "NOT_EXECUTED", "quality_status": "NOT_REVIEWED",
                                           "stage": "offline setup"}]),
        "collection_metadata_template": pd.DataFrame(columns=[
            "provider", "source_url", "data_reference_date", "collected_at_utc", "raw_path", "processed_path", "sha256",
        ]),
        "api_code_review_checklist": pd.DataFrame({"review": [
            "공식 요청 변수와 인증 위치", "HTTP 상태와 업무 응답", "응답 타입과 크기",
            "timeout·재시도·호출량·pagination 구분", "로그와 공개 출력에서 인증 제거",
        ]}),
    }
    for name, frame in rows.items():
        frame.to_csv(report / f"ch13_{name}.csv", index=False)
    (report / "ch13_external_data_summary.md").write_text(
        "# Chapter 13 준비 단계\n\n준비 과정의 네트워크 요청은 0회입니다. "
        "실제 다운로드의 UTC 시각, 출처, 이용조건과 원본 해시는 data/external/metadata에 있습니다. "
        "품질 검증과 병합 결과는 Notebook에서 확인합니다.\n", encoding="utf-8",
    )
    return {"outputs": {"network_gate": gate, "env_status": statuses}}
