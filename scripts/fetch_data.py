import json
import os
import urllib.request
from datetime import datetime, timezone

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

def fetch_json(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))

def get_team_last5(league_slug, team_id):
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{league_slug}/teams/{team_id}/schedule"
    try:
        data = fetch_json(url)
        events = data.get("events", [])
        completed = []
        for ev in events:
            comp = (ev.get("competitions") or [{}])[0]
            status = comp.get("status", {}).get("type", {}).get("completed", False)
            if status:
                competitors = comp.get("competitors", [])
                home = next((c for c in competitors if c.get("homeAway") == "home"), {})
                away = next((c for c in competitors if c.get("homeAway") == "away"), {})
                completed.append({
                    "date": ev.get("date", "")[:10],
                    "homeTeam": home.get("team", {}).get("displayName", ""),
                    "homeId": home.get("team", {}).get("id", ""),
                    "awayTeam": away.get("team", {}).get("displayName", ""),
                    "awayId": away.get("team", {}).get("id", ""),
                    "homeScore": home.get("score", {}).get("value", 0) if isinstance(home.get("score"), dict) else home.get("score", 0),
                    "awayScore": away.get("score", {}).get("value", 0) if isinstance(away.get("score"), dict) else away.get("score", 0),
                })
        return completed[-5:][::-1]
    except Exception:
        return []

def main():
    output = {
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "leagues": []
    }

    for lg in LEAGUES:
        url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{lg['slug']}/scoreboard"
        matches = []
        try:
            data = fetch_json(url)
            for ev in data.get("events", []):
                comp = (ev.get("competitions") or [{}])[0]
                competitors = comp.get("competitors", [])
                home = next((c for c in competitors if c.get("homeAway") == "home"), {})
                away = next((c for c in competitors if c.get("homeAway") == "away"), {})

                h_team = home.get("team", {})
                a_team = away.get("team", {})
                h_id = h_team.get("id", "")
                a_id = a_team.get("id", "")

                h_last5 = get_team_last5(lg["slug"], h_id) if h_id else []
                a_last5 = get_team_last5(lg["slug"], a_id) if a_id else []

                # H2H extraído de los partidos reales disponibles entre ambos
                h2h = [
                    m for m in h_last5
                    if (m["homeId"] == h_id and m["awayId"] == a_id) or (m["homeId"] == a_id and m["awayId"] == h_id)
                ][:5]

                matches.append({
                    "id": ev.get("id", ""),
                    "date": ev.get("date", ""),
                    "status": comp.get("status", {}).get("type", {}).get("shortDetail", "Programado"),
                    "venue": comp.get("venue", {}).get("fullName", "Estadio por confirmar"),
                    "homeTeam": h_team.get("displayName", "Local"),
                    "homeId": h_id,
                    "homeCrest": h_team.get("logo", ""),
                    "awayTeam": a_team.get("displayName", "Visitante"),
                    "awayId": a_id,
                    "awayCrest": a_team.get("logo", ""),
                    "homeLast5": h_last5,
                    "awayLast5": a_last5,
                    "h2h": h2h
                })
        except Exception as e:
            print(f"Aviso en {lg['slug']}: {e}")

        output["leagues"].append({
            "slug": lg["slug"],
            "name": lg["name"],
            "matches": matches
        })

    os.makedirs("data", exist_ok=True)
    with open("data/matches.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print("Archivo data/matches.json actualizado correctamente.")

if __name__ == "__main__":
    main()
