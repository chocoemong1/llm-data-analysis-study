"""Run Chapter 14-1 with a fixed demo or explicitly enabled live requests."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import pandas as pd
import requests

from tourism_data import NAMES, collect_live, fixture, normalize, request_json

ROOT = Path(__file__).resolve().parent


def gemini_summary(summary):
    key, model = os.getenv("GEMINI_API_KEY"), os.getenv("GEMINI_MODEL", "")
    if not key or not re.fullmatch(r"[a-zA-Z0-9._-]+", model):
        raise ValueError("Gemini key and current model name required")
    prompt = ("아래 검증된 집계만 요약하세요. 새로운 수치와 원인 추정은 금지합니다. "
              "검색 관심도는 실제 검색 건수가 아닌 상대지수입니다.\n" + json.dumps(summary, ensure_ascii=False))
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    with requests.Session() as session:
        _, response = request_json(session, "Gemini", "POST", url, headers={"x-goog-api-key": key},
                                   json={"contents": [{"parts": [{"text": prompt}]}]})
    return "\n".join(p["text"] for p in response["candidates"][0]["content"]["parts"] if "text" in p)


def render_pdf(path, trend, summary, mode):
    font = os.getenv("CH14_KOREAN_FONT")
    if font:
        font_manager.fontManager.addfont(font)
        bold_font = Path(font).with_name("NotoSansKR-Bold.ttf")
        if bold_font.is_file():
            font_manager.fontManager.addfont(bold_font)
        plt.rcParams["font.family"] = font_manager.FontProperties(fname=font).get_name()
    plt.rcParams["pdf.fonttype"] = 42
    labels = list(NAMES.values()) if font else []
    def name(code):
        return NAMES[code] if labels else code
    keywords = {"여행": "Travel", "축제": "Festival", "캠핑": "Camping", "맛집": "Dining"}
    fig = plt.figure(figsize=(8.27, 11.69), facecolor="#f5f8fc")
    fig.text(.10, .93, "관광 트렌드 보고서" if font else "Tourism trend report",
             fontsize=25, color="#173759")
    fig.text(.10, .88, f"{mode}  |  KTO {summary['reference_month']}  |  SEOUL", fontsize=12)
    fig.text(.10, .81, ("체류 강도 상위  " if font else "Stay leader  ") +
             f"{name(summary['stay']['region_code'])} · {summary['stay']['stay_strength']:.1f}", fontsize=14)
    fig.text(.10, .76, ("소비 강도 상위  " if font else "Spending leader  ") +
             f"{name(summary['consumption']['region_code'])} · {summary['consumption']['consumption_strength']:.1f}", fontsize=14)
    fig.text(.10, .71, f"Regions: {summary['regions']}    |    Trend points: {len(trend)}", fontsize=12)
    ax = fig.add_axes((.16, .30, .72, .34))
    for key, group in trend.groupby("keyword"):
        ax.plot(pd.to_datetime(group["reference_date"]), group["ratio"], marker="o",
                label=key if font else keywords.get(key, "Series"))
    ax.set_ylim(0, 106)
    ax.set_title("NAVER 검색 관심도 (상대지수)" if font else "NAVER search interest (relative index)")
    ax.grid(alpha=.22)
    ax.legend(ncol=2)
    fig.autofmt_xdate()
    if font:
        text = ("합성 실습 자료로 만든 보고서입니다.\n" if mode == "SYNTHETIC_DEMO_ONLY" else "") + \
               "검색 관심도는 0–100 상대지수입니다.\n관광 지표와 단위를 공유하지 않으며, 동시 변화로 원인을 판단할 수 없습니다."
    else:
        text = "0–100 relative interest. Different units from the KTO indicators.\nThis comparison cannot establish causation."
    fig.text(.10, .15, text, fontsize=11, linespacing=1.6)
    fig.savefig(path)
    plt.close(fig)


def run(out, live, use_llm):
    mode = "LIVE" if live else "SYNTHETIC_DEMO_ONLY"
    texts = collect_live() if live else {k: json.dumps(v, ensure_ascii=False) for k, v in fixture().items()}
    trend, demand, places = normalize({k: json.loads(v) for k, v in texts.items()})
    out.mkdir(parents=True, exist_ok=True)
    if live:
        raw_dir = out / "raw" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        raw_dir.mkdir(parents=True, exist_ok=False)
        for k, text in texts.items():
            with (raw_dir / f"{k}.json").open("x", encoding="utf-8") as file:
                file.write(text)
    combined = demand[demand.region_code.ne("11")]
    history = trend.sort_values("reference_date").copy()
    history["previous_ratio"] = history.groupby("keyword")["ratio"].shift()
    history["change_points"] = history["ratio"] - history["previous_ratio"]
    latest = history.groupby("keyword").tail(1).sort_values("ratio", ascending=False)
    latest = latest.astype(object).where(latest.notna(), None)
    summary = {
        "mode": mode, "reference_month": demand["reference_date"].iloc[0][:7],
        "regions": len(demand), "representative_places": len(places) if places is not None else None,
        "stay": combined.nlargest(1, "stay_strength")[["region_code", "stay_strength"]].iloc[0].to_dict(),
        "consumption": combined.nlargest(1, "consumption_strength")[["region_code", "consumption_strength"]].iloc[0].to_dict(),
        "trend_latest": latest.to_dict("records"),
        "input_sha256": {name: hashlib.sha256(text.encode()).hexdigest() for name, text in texts.items()},
        "llm_status": "REVIEW_REQUIRED" if use_llm else "SKIPPED",
    }
    if use_llm:
        (out / "llm_draft.md").write_text(gemini_summary(summary), encoding="utf-8")
    frames = {"naver_trend": trend, "tourism_demand_seed": demand}
    if places is not None:
        frames["local_places_seed"] = places
    for name, frame in frames.items():
        path = out / f"{name}.csv"
        frame.to_csv(path, index=False)
        pd.testing.assert_frame_equal(pd.read_csv(path, dtype={k: str for k in ("region_code", "reference_date")}),
                                      frame, check_dtype=False)
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    render_pdf(out / "tourism_trend_report.pdf", trend, summary, mode)
    place_result = len(places) if places is not None else "not collected in 14-1"
    print(f"PIPELINE SUCCESS | {mode} | trend={len(trend)} | regions={len(demand)} | places={place_result}")
    print(f"OUTPUT RELOAD PASS | sources verified | LLM {summary['llm_status']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "local_runs" / "demo")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--llm-draft", action="store_true")
    args = parser.parse_args()
    if args.llm_draft and not args.live:
        parser.error("--llm-draft requires --live")
    if args.live and args.out == ROOT / "local_runs" / "demo":
        parser.error("--live requires its own non-demo --out directory")
    try:
        run(args.out, args.live, args.llm_draft)
    except Exception as exc:
        print(f"PIPELINE FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
