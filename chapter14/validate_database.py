"""Verify the Chapter 14-2 DB on a fresh PostgreSQL instance and export its demo."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pandas as pd

from tourism_data import NAMES, fixture, normalize

ROOT = Path(__file__).resolve().parent


def insert(table, record):
    def literal(value):
        return "'" + str(value).replace("'", "''") + "'"
    return f"insert into public.{table} ({','.join(record)}) values ({','.join(map(literal,record.values()))});"


def run():
    command = [os.getenv("CH14_PSQL", "psql"), "-X", "-qAt", "-v", "ON_ERROR_STOP=1"]

    def sql(statement):
        return subprocess.run(command, input=statement, text=True, capture_output=True, check=True).stdout.strip()

    # This harness requires a dedicated, fresh database with Supabase-equivalent roles.
    sql((ROOT / "supabase/001_tourism.sql").read_text(encoding="utf-8"))
    raw = fixture()
    _, demand, places = normalize(raw)
    if len(sys.argv) > 1:
        seed = Path(sys.argv[1])
        demand = pd.read_csv(seed / "tourism_demand_seed.csv", dtype={"region_code": str})
        places = pd.read_csv(seed / "local_places_seed.csv", dtype={"region_code": str}, keep_default_na=False)
    sql("\n".join(insert("regions", {"region_code": k, "name": v}) for k, v in NAMES.items()))
    sql("\n".join(insert("tourism_demand", r) for r in demand.to_dict("records")))
    sql("\n".join(insert("local_places", {"place_key": f"seed-{i}", **row}) for i, row in enumerate(places.to_dict("records"))))
    assert sql("select count(*) from tourism_demand where raw_id is null") == "26"
    assert sql("select count(*) from local_places where raw_id is null") == "3"
    print("SEED IMPORT PASS | 26 tourism rows, 3 place rows")

    fields = dict(zip(("naver_trend_raw", "tourism_demand_raw", "tourism_consumption_raw", "naver_local_raw"),
                      (json.dumps(raw[key], ensure_ascii=False) for key in ("trend", "stay", "consumption", "local"))))
    # The same demo place set is now refreshed via the batch path.
    sql("delete from local_places where raw_id is null")
    write = lambda values: sql("set role service_role;\n" + insert("raw_api_data", values))
    write(fields)
    assert sql("""select status||'|'||trend_rows||'|'||tourism_rows||'|'||place_rows
                  from collection_runs where status='PROCESSED'""") == "PROCESSED|40|26|3"
    print("TRIGGER PASS | PROCESSED | 40 trend points, 26 complete region pairs, 3 markers")

    write(fields)
    assert sql("select (select count(*) from naver_trend),(select count(*) from tourism_demand),(select count(*) from local_places)") == "40|26|3"
    assert sql("select count(*) from tourism_demand where raw_id=2") == "26"
    print("RETRY PASS | 2 raw snapshots, stable normalized keys and row counts")

    write({**fields, "naver_local_raw": '{"items":[]}'})
    assert sql("select process_status from raw_api_data where id=3") == "ERROR"
    assert sql("select count(*) from naver_trend where raw_id=3") == "0"
    assert sql("select count(*) from tourism_demand where raw_id=3") == "0"
    print("ROLLBACK PASS | malformed Local batch ERROR, earlier results preserved")

    write({**fields, "tourism_consumption_raw": fields["tourism_consumption_raw"].replace("202508", "202509")})
    assert sql("select process_status from raw_api_data where id=4") == "ERROR"
    assert sql("select count(*) from tourism_demand where raw_id <> 2") == "0"
    print("JOIN GUARD PASS | mismatched reference months rejected")

    assert sql("set role anon; select count(*) from tourism_demand;") == "26"
    for action in ("select id from raw_api_data;", "update tourism_demand set stay_strength=0;"):
        try:
            sql("set role anon; " + action)
        except subprocess.CalledProcessError as exc:
            assert "permission denied" in exc.stderr
        else:
            raise AssertionError("Anonymous access guard failed")
    print("READ POLICY PASS | anon reads normalized data only, mutation and raw read denied")
    tables = {"regions": "region_code", "tourism_demand": "reference_date, region_code",
              "naver_trend": "reference_date, keyword", "local_places": "name"}
    demo = {k: json.loads(sql(f"select json_agg(t) from (select * from public.{k} order by {order}) t;"))
            for k, order in tables.items()}
    demo["ai_region_analysis"] = []
    demo["mode"] = "SYNTHETIC_DEMO_ONLY"
    (ROOT / "dashboard/demo.json").write_text(json.dumps(demo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    try:
        run()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.stderr)
