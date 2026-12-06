import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

LEAGUES = [
    {"slug": "col.1", "name": "Colombia — Categoría Primera A"},
    {"slug": "arg.1", "name": "Argentina — Liga Profesional"},
    {"slug": "bra.1", "name": "Brasil — Série A"},
    {"slug": "eng.1", "name": "Inglaterra — Premier League"},
    {"slug": "esp.1", "name": "España — LaLiga"},
    {"slug": "ita.1", "name": "Italia — Serie A"},
    {"slug": "ger.1", "name": "Alemania — Bundesliga"},
    {"slug": "fra.1", "name": "Francia — Ligue 1"},
    {"slug": "mex.1", "name": "México — Liga MX"},
    {"slug": "uefa.champions", "name": "UEFA — Champions League"},
    {"slug": "uefa.europa", "name": "UEFA — Europa League"},
    {"slug": "fifa.worldq.conmebol", "name": "Eliminatorias Mundialistas (CONMEBOL)"},
    {"slug": "uefa.euro", "name": "Eurocopa"},
    {"slug": "conmebol.america", "name": "Copa América"},
]

HEADERS = {"User-Agent": "Mozilla/5.0"}
LOCAL_TZ = ZoneInfo("America/Bogota")


def fetch_json(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def score_value(raw_score):
    if isinstance(raw_score, dict):
        return raw_score.get("value", 0)
    return raw_score if raw_score not in (None, "") else 0


def get_team_last5(league_slug, team_id):
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{league_slug}/teams/{team_id}/schedule"
    try:
        data = fetch_json(url)
        events = data.get("events", [])
        completed = []
        for ev in events:
            comp = (ev.get("competitions") or [{}])[0]
            if comp.get("status", {}).get("type", {}).get("completed", False):
                competitors = comp.get("competitors", [])
                home = next((c for c in competitors if c.get("homeAway") == "home"), {})
                away = next((c for c in competitors if c.get("homeAway") == "away"), {})
                completed.append({
                    "date": ev.get("date", "")[:10],
                    "homeTeam": home.get("team", {}).get("displayName", ""),
                    "homeId": str(home.get("team", {}).get("id", "")),
                    "awayTeam": away.get("team", {}).get("displayName", ""),
                    "awayId": str(away.get("team", {}).get("id", "")),
                    "homeScore": score_value(home.get("score")),
                    "awayScore": score_value(away.get("score")),
                })
        return completed[-5:][::-1]
    except Exception:
        return []


def is_today_or_tomorrow(iso_date_str, allowed_dates):
    if not iso_date_str:
        return False
    try:
        dt_utc = datetime.fromisoformat(iso_date_str.replace("Z", "+00:00"))
        local_day = dt_utc.astimezone(LOCAL_TZ).strftime("%Y-%m-%d")
        return local_day in allowed_dates
    except Exception:
        return False


def parse_events(raw_events, league_slug, seen_ids, cache_last5, allowed_dates):
    parsed = []
    for ev in raw_events:
        ev_id = str(ev.get("id", ""))
        if ev_id and ev_id in seen_ids:
            continue

        ev_date = ev.get("date", "")
        if not is_today_or_tomorrow(ev_date, allowed_dates):
            continue

        if ev_id:
            seen_ids.add(ev_id)

        comp = (ev.get("competitions") or [{}])[0]
        status_type = comp.get("status", {}).get("type", {})
        state = str(status_type.get("state", "")).lower()
        status_name = str(status_type.get("name", "")).upper()
        is_completed = bool(status_type.get("completed", False))

        is_upcoming = (not is_completed) or (state == "pre") or ("SCHEDULED" in status_name)

        competitors = comp.get("competitors", [])
        home = next((c for c in competitors if c.get("homeAway") == "home"), {})
        away = next((c for c in competitors if c.get("homeAway") == "away"), {})

        h_team = home.get("team", {})
        a_team = away.get("team", {})
        h_id = str(h_team.get("id", ""))
        a_id = str(a_team.get("id", ""))

        if h_id and h_id not in cache_last5:
            cache_last5[h_id] = get_team_last5(league_slug, h_id)
        if a_id and a_id not in cache_last5:
            cache_last5[a_id] = get_team_last5(league_slug, a_id)

        h_last5 = cache_last5.get(h_id, [])
        a_last5 = cache_last5.get(a_id, [])

        h2h = [
            m for m in h_last5
            if (m["homeId"] == h_id and m["awayId"] == a_id) or (m["homeId"] == a_id and m["awayId"] == h_id)
        ][:5]

        parsed.append({
            "id": ev_id,
            "date": ev_date,
            "isUpcoming": is_upcoming,
            "status": status_type.get("shortDetail", "Programado"),
            "venue": comp.get("venue", {}).get("fullName", "Estadio por confirmar"),
            "homeTeam": h_team.get("displayName", "Local"),
            "homeId": h_id,
            "homeCrest": h_team.get("logo", ""),
            "awayTeam": a_team.get("displayName", "Visitante"),
            "awayId": a_id,
            "awayCrest": a_team.get("logo", ""),
            "homeLast5": h_last5,
            "awayLast5": a_last5,
            "h2h": h2h,
        })
    return parsed


def main():
    now_local = datetime.now(LOCAL_TZ)
    today_local = now_local.date()
    tomorrow_local = today_local + timedelta(days=1)

    target_days = [today_local, tomorrow_local]
    allowed_dates = {d.strftime("%Y-%m-%d") for d in target_days}

    output = {
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "windowDates": sorted(list(allowed_dates)),
        "leagues": [],
    }

    for lg in LEAGUES:
        seen_ids = set()
        cache_last5 = {}
        matches = []

        for day_obj in target_days:
            ymd = day_obj.strftime("%Y%m%d")
            try:
                day_data = fetch_json(
                    f"https://site.api.espn.com/apis/site/v2/sports/soccer/{lg['slug']}/scoreboard?dates={ymd}"
                )
                matches.extend(
                    parse_events(day_data.get("events", []), lg["slug"], seen_ids, cache_last5, allowed_dates)
                )
            except Exception as e:
                print(f"Aviso en {lg['slug']} ({ymd}): {e}")

        matches.sort(key=lambda x: x.get("date", ""))

        output["leagues"].append({
            "slug": lg["slug"],
            "name": lg["name"],
            "matches": matches,
        })

    os.makedirs("data", exist_ok=True)
    with open("data/matches.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print("Archivo data/matches.json actualizado solo con partidos de hoy y mañana.")


if __name__ == "__main__":
    main()
