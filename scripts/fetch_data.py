import html
import json
import os
import re
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone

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

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9,es;q=0.8",
}


def fetch_json(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_text(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=12) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def normalize_team_name(name):
    if not name:
        return ""
    text = html.unescape(str(name)).lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"\b(fc|cf|sc|ac|cd|ca|sd|afc|cfc|club|de|del|la|las|los|el|u21|u23|b)\b", " ", text)
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def load_forebet_predictions():
    """Obtiene predicciones de Forebet de forma segura; devuelve {} si falla o bloquea."""
    predictions = {}
    urls = [
        "https://www.forebet.com/en/football-predictions-for-today",
        "https://www.forebet.com/en/football-predictions-for-tomorrow",
    ]
    for url in urls:
        try:
            raw_html = fetch_text(url)
            clean_text = re.sub(r"<[^>]+>", " | ", raw_html)
            clean_text = html.unescape(clean_text)
            # Busca patrones típicos con marcador exacto (ej. "1 - 2" o "2 - 1") y etiqueta 1/X/2
            matches = re.findall(
                r"([A-Za-z0-9 .'\-]{2,40}?)\s*(?:\||-)\s*([A-Za-z0-9 .'\-]{2,40}?)\s*\|\s*([1X2])\s*\|\s*(\d+\s*-\s*\d+)",
                clean_text,
            )
            for h_raw, a_raw, pred_1x2, exact_score in matches:
                h_key = normalize_team_name(h_raw)
                a_key = normalize_team_name(a_raw)
                if h_key and a_key and h_key != a_key:
                    predictions[(h_key, a_key)] = {
                        "forebetPred": pred_1x2.strip(),
                        "forebetScore": re.sub(r"\s+", "", exact_score),
                    }
        except Exception as e:
            print(f"Forebet omitido ({url}): {e}")
            continue
    return predictions


def match_forebet(home_name, away_name, forebet_map):
    if not forebet_map:
        return None, None
    h_key = normalize_team_name(home_name)
    a_key = normalize_team_name(away_name)
    if (h_key, a_key) in forebet_map:
        item = forebet_map[(h_key, a_key)]
        return item.get("forebetPred"), item.get("forebetScore")

    # Coincidencia parcial segura si el nombre de un equipo incluye al otro
    for (fh, fa), item in forebet_map.items():
        if h_key and a_key and (h_key in fh or fh in h_key) and (a_key in fa or fa in a_key):
            return item.get("forebetPred"), item.get("forebetScore")
    return None, None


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


def parse_events(raw_events, league_slug, seen_ids, cache_last5, forebet_map):
    parsed = []
    for ev in raw_events:
        ev_id = str(ev.get("id", ""))
        if ev_id and ev_id in seen_ids:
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
        h_name = h_team.get("displayName", "Local")
        a_name = a_team.get("displayName", "Visitante")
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

        fb_pred, fb_score = None, None
        try:
            fb_pred, fb_score = match_forebet(h_name, a_name, forebet_map)
        except Exception:
            fb_pred, fb_score = None, None

        parsed.append({
            "id": ev_id,
            "date": ev.get("date", ""),
            "isUpcoming": is_upcoming,
            "status": status_type.get("shortDetail", "Programado"),
            "venue": comp.get("venue", {}).get("fullName", "Estadio por confirmar"),
            "homeTeam": h_name,
            "homeId": h_id,
            "homeCrest": h_team.get("logo", ""),
            "awayTeam": a_name,
            "awayId": a_id,
            "awayCrest": a_team.get("logo", ""),
            "homeLast5": h_last5,
            "awayLast5": a_last5,
            "h2h": h2h,
            "forebetPred": fb_pred,
            "forebetScore": fb_score,
        })
    return parsed


def main():
    now_utc = datetime.now(timezone.utc)
    forebet_map = {}
    try:
        forebet_map = load_forebet_predictions()
    except Exception as e:
        print(f"Aviso general Forebet: {e}")

    output = {
        "updatedAt": now_utc.isoformat(),
        "leagues": [],
    }

    day_offsets = [-1, 0, 1, 2]

    for lg in LEAGUES:
        seen_ids = set()
        cache_last5 = {}
        matches = []

        for offset in day_offsets:
            day_str = (now_utc + timedelta(days=offset)).strftime("%Y%m%d")
            try:
                day_data = fetch_json(
                    f"https://site.api.espn.com/apis/site/v2/sports/soccer/{lg['slug']}/scoreboard?dates={day_str}"
                )
                matches.extend(
                    parse_events(day_data.get("events", []), lg["slug"], seen_ids, cache_last5, forebet_map)
                )
            except Exception:
                continue

        upcoming = sorted([m for m in matches if m.get("isUpcoming")], key=lambda x: x.get("date", ""))
        recent = sorted([m for m in matches if not m.get("isUpcoming")], key=lambda x: x.get("date", ""), reverse=True)

        output["leagues"].append({
            "slug": lg["slug"],
            "name": lg["name"],
            "matches": upcoming + recent,
        })

    os.makedirs("data", exist_ok=True)
    with open("data/matches.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print("Archivo data/matches.json actualizado correctamente.")


if __name__ == "__main__":
    main()
