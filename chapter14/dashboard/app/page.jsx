import { createClient } from "@supabase/supabase-js";
import demo from "../demo.json";
import Dashboard from "./dashboard";

export const dynamic = "force-dynamic";

export default async function Page() {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
  if (!url && !key) return <Dashboard data={demo} />;
  if (!url || !key || !key.startsWith("sb_publishable_")) {
    return <main><h1>Supabase 설정을 확인하세요</h1><p>프로젝트 URL과 Publishable Key가 필요합니다.</p></main>;
  }
  try {
    const client = createClient(url, key, {
      auth: { persistSession: false },
      global: { fetch: (input, init) => fetch(input, { ...init, cache: "no-store", signal: AbortSignal.timeout(9000) }) },
    });
    const queries = {
      regions: client.from("regions").select("name,region_code").order("region_code"),
      tourism_demand: client.from("tourism_demand").select("reference_date,region_code,stay_strength,consumption_strength").order("reference_date", { ascending: false }).limit(416),
      naver_trend: client.from("naver_trend").select("reference_date,keyword,ratio").order("reference_date", { ascending: false }).limit(480),
      local_places: client.from("local_places").select("region_code,name,category,address,latitude,longitude,raw_id").order("raw_id", { ascending: false, nullsFirst: false }).limit(5),
      ai_region_analysis: client.from("ai_region_analysis").select("analysis_date,region_code,summary,limitations").order("analysis_date", { ascending: false }).limit(200),
    };
    const entries = await Promise.all(Object.entries(queries).map(async ([name, query]) => {
      const { data, error } = await query;
      if (error) throw new Error("Supabase query failed");
      return [name, data];
    }));
    const data = Object.fromEntries(entries);
    const latestPlaceBatch = data.local_places[0]?.raw_id;
    data.local_places = data.local_places.filter(place => place.raw_id === latestPlaceBatch);
    return <Dashboard data={{ ...data, mode: "LIVE" }} />;
  } catch {
    return <main><h1>관광 데이터를 불러올 수 없습니다</h1><p>Supabase 연결, 테이블과 조회 정책을 확인해 주세요.</p></main>;
  }
}
