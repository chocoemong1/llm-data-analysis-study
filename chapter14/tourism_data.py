"""Fixture generation, official request contracts, and normalized tourism data."""
from datetime import date
from html import unescape
import json
import math
import os
import re
from pathlib import Path

import pandas as pd
import requests

NAVER = "https://naverapihub.apigw.ntruss.com"
KTO = "https://apis.data.go.kr/B551011/AreaTarDemDsService"
KEYWORDS = ("여행", "축제", "캠핑", "맛집")
NAMES = dict(zip(
    ("11110", "11140", "11170", "11200", "11215", "11230", "11260", "11290", "11305",
     "11320", "11350", "11380", "11410", "11440", "11470", "11500", "11530", "11545",
     "11560", "11590", "11620", "11650", "11680", "11710", "11740"),
    ("종로구", "중구", "용산구", "성동구", "광진구", "동대문구", "중랑구", "성북구", "강북구",
     "도봉구", "노원구", "은평구", "서대문구", "마포구", "양천구", "강서구", "구로구", "금천구",
     "영등포구", "동작구", "관악구", "서초구", "강남구", "송파구", "강동구"),
))
NAMES["11"] = "서울특별시"


def fixture():
    def tourism(field, code_field, code, base):
        items = [{"baseYm": "202508", "areaCd": "11", "signguCd": k if k != "11" else "0",
                  code_field: code, field: str(base + (i * 13) % 46)}
                 for i, k in enumerate(NAMES)]
        return {"response": {"header": {"resultCode": "0000", "resultMsg": "OK"},
                             "body": {"totalCount": len(items), "items": {"item": items}}}}

    trend = {"timeUnit": "month", "results": [
        {"title": k, "data": [{"period": f"2025-{m:02}-01", "ratio": 35 + (m * (i + 5)) % 49}
                             for m in range(1, 11)]}
        for i, k in enumerate(KEYWORDS)
    ]}
    trend["results"][0]["data"][-1]["ratio"] = 100
    places = {"items": [
        {"title": "<b>데모 전망대</b>", "category": "관광지", "roadAddress": "데모 좌표 A", "mapx": "126.976", "mapy": "37.575"},
        {"title": "데모 역사 산책로", "category": "역사", "roadAddress": "데모 좌표 B", "mapx": "126.991", "mapy": "37.563"},
        {"title": "데모 휴식 공원", "category": "공원", "roadAddress": "데모 좌표 C", "mapx": "127.015", "mapy": "37.549"},
    ]}
    return {"trend": trend, "stay": tourism("tarSjrnDsIxVal", "tarSjrnDsIxCd", "21", 42),
            "consumption": tourism("tarExpDsIxVal", "tarExpDsIxCd", "22", 47), "local": places}


def request_json(session, name, method, url, **kwargs):
    try:
        with session.request(method, url, timeout=(3, 25), stream=True, allow_redirects=False, **kwargs) as result:
            if result.status_code != 200:
                raise ValueError(f"{name}: HTTP {result.status_code}")
            if "json" not in result.headers.get("Content-Type", "").lower():
                raise ValueError(f"{name}: JSON Content-Type required")
            body = result.raw.read(2_000_001, decode_content=True)
            if not 0 < len(body) <= 2_000_000:
                raise ValueError(f"{name}: invalid body size")
            return body.decode("utf-8"), json.loads(body)
    except (requests.RequestException, OSError) as exc:
        # Service keys may be present in request URLs.
        raise RuntimeError(f"{name}: connection or read failed") from None


def collect_live(*, include_local=False):
    names = ("NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET", "TOURISM_SERVICE_KEY", "TOURISM_BASE_YM")
    config = {name: os.getenv(name, "").strip() for name in names}
    absent = [name for name, value in config.items() if not value]
    if absent:
        raise ValueError("Missing variables: " + ", ".join(absent))
    month = config["TOURISM_BASE_YM"]
    if not re.fullmatch(r"\d{4}(0[1-9]|1[0-2])", month):
        raise ValueError("TOURISM_BASE_YM must be a published YYYYMM")
    headers = {"X-NCP-APIGW-API-KEY-ID": config["NAVER_CLIENT_ID"],
               "X-NCP-APIGW-API-KEY": config["NAVER_CLIENT_SECRET"]}
    end = date.today()
    start = end.replace(year=end.year - 1, day=1)
    search = {"startDate": start.isoformat(), "endDate": end.isoformat(), "timeUnit": "month",
              "keywordGroups": [{"groupName": k, "keywords": [k]} for k in KEYWORDS]}
    params = {"serviceKey": config["TOURISM_SERVICE_KEY"], "baseYm": month, "areaCd": "11",
              "MobileOS": "ETC", "MobileApp": "Chapter14", "pageNo": 1, "numOfRows": 100, "_type": "json"}
    with requests.Session() as session:
        calls = {
            "trend": request_json(session, "Trend", "POST", NAVER + "/search-trend/v1/search", headers=headers, json=search),
            "stay": request_json(session, "KTO stay", "GET", KTO + "/areaTarSjrnDsList",
                                 params={**params, "tarSjrnDsIxCd": "21"}),
            "consumption": request_json(session, "KTO consumption", "GET", KTO + "/areaTarExpDsList",
                                        params={**params, "tarExpDsIxCd": "22"}),
        }
        if include_local:
            calls["local"] = request_json(
                session, "Local", "GET", NAVER + "/search/v1/local", headers=headers,
                params={"query": "서울 관광지", "display": 5, "start": 1, "sort": "comment", "format": "json"},
            )
    return {k: v[0] for k, v in calls.items()}


def normalize(raw):
    if raw["trend"].get("timeUnit") != "month":
        raise ValueError("Trend response must use the requested month unit")
    trend = pd.DataFrame([{"reference_date": value["period"], "keyword": group["title"], "ratio": float(value["ratio"])}
                          for group in raw["trend"]["results"] for value in group["data"]])
    if trend.empty or not trend["ratio"].between(0, 100).all() or trend.duplicated(["reference_date", "keyword"]).any():
        raise ValueError("Trend range, coverage or key validation failed")
    dates = pd.to_datetime(trend["reference_date"], format="%Y-%m-%d", errors="raise")
    if not dates.dt.day.eq(1).all():
        raise ValueError("Trend rows must be monthly")

    def tourism(name, code_field, expected_code, value_field, output_field):
        result = raw[name]["response"]
        if result["header"]["resultCode"] != "0000":
            raise ValueError(f"{name}: API business error")
        body = result["body"]
        items = body["items"]["item"]
        if len(items) != int(body["totalCount"]) or len(items) != 26:
            raise ValueError(f"{name}: expected one full page of 26 Seoul regions")
        rows = []
        for item in items:
            if item[code_field] != expected_code or item["areaCd"] != "11":
                raise ValueError(f"{name}: unexpected indicator or area")
            month = pd.to_datetime(item["baseYm"], format="%Y%m").strftime("%Y-%m-01")
            code = item["signguCd"] if item["signguCd"] != "0" else "11"
            score = float(item[value_field])
            if code not in NAMES or not math.isfinite(score) or score < 0:
                raise ValueError(f"{name}: invalid region or value")
            rows.append({"reference_date": month, "region_code": code, output_field: score})
        return pd.DataFrame(rows)

    stay = tourism("stay", "tarSjrnDsIxCd", "21", "tarSjrnDsIxVal", "stay_strength")
    spending = tourism("consumption", "tarExpDsIxCd", "22", "tarExpDsIxVal", "consumption_strength")
    keys = ["reference_date", "region_code"]
    demand = stay.merge(spending, on=keys, how="outer", validate="one_to_one", indicator=True)
    if not demand["_merge"].eq("both").all() or demand.reference_date.nunique() != 1 or demand.region_code.nunique() != 26:
        raise ValueError("Tourism month/region coverage differs")
    demand = demand.drop(columns="_merge")
    if "local" not in raw:
        return trend, demand, None
    items = raw["local"]["items"]
    if not 1 <= len(items) <= 5:
        raise ValueError("Local response must contain 1–5 representatives")
    rows = []
    for item in items:
        lon, lat = float(item["mapx"]), float(item["mapy"])
        if abs(lon) > 180 and abs(lat) > 90:
            lon, lat = lon / 10**7, lat / 10**7
        title = unescape(re.sub(r"<[^>]*>", "", item["title"])).strip()
        if not title or not (126.7 <= lon <= 127.3 and 37.4 <= lat <= 37.75):
            raise ValueError("Local place title or Seoul coordinate invalid")
        rows.append({"region_code": "11", "name": title, "category": item["category"],
                     "address": item.get("roadAddress") or item.get("address") or "",
                     "longitude": lon, "latitude": lat})
    places = pd.DataFrame(rows)
    if places.duplicated(["name", "address", "longitude", "latitude"]).any():
        raise ValueError("Duplicate Local places")
    return trend, demand, places
