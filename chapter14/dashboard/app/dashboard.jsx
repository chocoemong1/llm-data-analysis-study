"use client";

import { useEffect, useRef, useState } from "react";
import Script from "next/script";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

const colors = ["#057e84", "#ad4f24", "#3453a2", "#78558f"];
const format = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 2 });

function PlaceMap({ places, placesKey, demo }) {
  const key = process.env.NEXT_PUBLIC_NAVER_MAP_NCP_KEY_ID;
  const [ready, setReady] = useState(false);
  const [error, setError] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!ready || !ref.current || !window.naver?.maps) return;
    const { Map, LatLng, Marker, LatLngBounds } = window.naver.maps;
    const map = new Map(ref.current, { center: new LatLng(37.5665, 126.978), zoom: 11 });
    const bounds = new LatLngBounds();
    const markers = places.map(place => {
      const position = new LatLng(Number(place.latitude), Number(place.longitude));
      bounds.extend(position);
      return new Marker({ position, map, title: place.name });
    });
    if (markers.length > 1) map.fitBounds(bounds);
    if (markers.length === 1) map.setCenter(markers[0].getPosition());
    return () => { markers.forEach(marker => marker.setMap(null)); map.destroy(); };
  }, [ready, placesKey, places]);
  if (demo) {
    return <div className="coordinate-map" aria-label="테스트 좌표 배치">
      {places.map(p => <div key={p.name} className="point"
        style={{ left: (p.longitude - 126.94) / .12 * 100 + "%", top: (37.60 - p.latitude) / .08 * 100 + "%" }}>
        <span>{p.name}</span>
      </div>)}
      <small>테스트 좌표 배치 · WGS84</small>
    </div>;
  }
  if (!key || error) return <p className="empty">NAVER Maps 연결 설정이 필요합니다. 아래 목록에서 장소를 확인할 수 있습니다.</p>;
  return <>
    <Script src={"https://oapi.map.naver.com/openapi/v3/maps.js?ncpKeyId=" + encodeURIComponent(key)}
      onReady={() => setReady(true)} onError={() => setError(true)} strategy="afterInteractive" />
    <div className="coordinate-map" ref={ref} aria-label="NAVER 지도" />
  </>;
}

export default function Dashboard({ data }) {
  const demo = data.mode === "SYNTHETIC_DEMO_ONLY";
  const [region, chooseRegion] = useState("11");
  const [category, chooseCategory] = useState("");
  const [period, choosePeriod] = useState(12);
  const current = data.tourism_demand.filter(r => r.region_code === region)
    .sort((a, b) => b.reference_date.localeCompare(a.reference_date))[0];
  const allPlaces = data.local_places.filter(p => p.region_code === region);
  const places = allPlaces.filter(p => !category || p.category === category);
  const keywords = [...new Set(data.naver_trend.map(r => r.keyword))];
  const byDate = Object.groupBy(data.naver_trend, r => r.reference_date);
  const chart = Object.keys(byDate).sort().slice(-period).map(date => ({
    month: date.slice(0, 7), ...Object.fromEntries(byDate[date].map(r => [r.keyword, Number(r.ratio)])),
  }));
  const summary = data.ai_region_analysis.find(r => r.region_code === region);
  const regionName = data.regions.find(r => r.region_code === region)?.name ?? "서울특별시";
  const value = input => input == null ? "—" : format.format(input);
  return <main>
    <header>
      <p className="eyebrow">서울 · 관광 데이터 실습</p>
      <h1>서울 관광 데이터</h1>
      <p className="lead">지역별 체류·소비 강도와 NAVER 검색 관심도를 살펴봅니다.</p>
      <span className="mode">{demo ? "합성 테스트 데이터" : "Supabase 데이터"}</span>
    </header>
    <section className="controls" aria-label="대시보드 필터">
      <label>지역<select value={region} onChange={e => { chooseRegion(e.target.value); chooseCategory(""); }}>
        {data.regions.map(r => <option value={r.region_code} key={r.region_code}>{r.name}</option>)}
      </select></label>
      <label>검색 관심도 기간<select value={period} onChange={e => choosePeriod(Number(e.target.value))}>
        <option value={6}>최근 6개월</option><option value={12}>최근 12개월</option>
      </select></label>
      <label>장소 카테고리<select value={category} onChange={e => chooseCategory(e.target.value)}>
        <option value="">전체</option>{[...new Set(allPlaces.map(p => p.category))].map(x => <option key={x}>{x}</option>)}
      </select></label>
    </section>
    <section className="metrics" aria-label="핵심 지표">
      {[["관광 기준월", current?.reference_date.slice(0, 7) ?? "—"], ["관광 체류 강도", value(current?.stay_strength)],
        ["관광 소비 강도", value(current?.consumption_strength)], ["대표 장소", places.length + "곳"]].map(([label, stat]) =>
        <article className="card stat" key={label}><h2>{label}</h2><strong>{stat}</strong></article>)}
    </section>
    <div className="content">
      <section className="card panel">
        <h2>{regionName} 대표 장소</h2>
        <p>장소 검색 결과는 한 번에 최대 5건입니다.</p>
        {places.length ? <>
          <PlaceMap places={places} placesKey={region + category} demo={demo} />
          <ul className="places">{places.map(p => <li key={p.name + p.address}><strong>{p.name}</strong><span>{p.category}</span></li>)}</ul>
        </> : <p className="empty">선택한 지역과 카테고리의 대표 장소 자료가 없습니다.</p>}
      </section>
      <section className="card panel">
        <h2>NAVER 검색 관심도</h2>
        <p>선택 지역과 독립된 검색 상대지수 · 0–100</p>
        {chart.length ? <div className="chart"><ResponsiveContainer width="100%" height="100%">
          <LineChart data={chart} margin={{ left: -20, right: 12, top: 12, bottom: 8 }}>
            <CartesianGrid vertical={false} stroke="#e1eaf2" />
            <XAxis dataKey="month" tick={{ fontSize: 12 }} minTickGap={14} />
            <YAxis domain={[0, 100]} />
            <Tooltip /><Legend />
            {keywords.map((k, i) => <Line key={k} dataKey={k} stroke={colors[i % colors.length]} strokeWidth={2} dot={false} isAnimationActive={false} />)}
          </LineChart>
        </ResponsiveContainer></div> : <p className="empty">검색 관심도 자료가 없습니다.</p>}
      </section>
    </div>
    <section className="card panel">
      <h2>AI 지역 분석</h2>
      {summary ? <><p>{summary.analysis_date}</p><p>{summary.summary}</p><p>{summary.limitations}</p></>
        : <p>저장된 지역 분석이 없습니다.</p>}
    </section>
  </main>;
}
