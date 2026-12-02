import time
from curl_cffi.requests import AsyncSession
from fastapi import FastAPI
from fastapi.responses import JSONResponse

app = FastAPI(title="ATM Milano Real-time Proxy")

BASE = "https://giromilano.atm.it"
TP_API = f"{BASE}/proxy.tpportal/api/tpportal"

@app.get("/health")
async def health():
    return {"status": "ok"}

@app.get("/arrivi/{stop_id}")
async def get_arrivi(stop_id: str):
    if not stop_id.isdigit() or not (3 <= len(stop_id) <= 7):
        return JSONResponse(
            {"ok": False, "reason": "unsupported", "bookletUrl": None},
            status_code=400
        )

    async with AsyncSession(impersonate="chrome") as session:
        session.headers.update({
            "Referer": f"{BASE}/",
            "Accept": "application/json, text/plain, */*",
        })

        try:
            r = await session.get(f"{TP_API}/tpl/stops/{stop_id}/linesummary", timeout=10)
        except Exception as e:
            return JSONResponse(
                {"ok": False, "reason": "unreachable", "bookletUrl": None, "error": str(e)},
                status_code=502
            )

        if r.status_code == 403:
            return JSONResponse(
                {"ok": False, "reason": "blocked", "bookletUrl": None},
                status_code=403
            )
        if r.status_code == 404:
            return JSONResponse(
                {"ok": False, "reason": "not_found", "bookletUrl": None},
                status_code=404
            )
        if r.status_code >= 400:
            return JSONResponse(
                {"ok": False, "reason": "error", "bookletUrl": None},
                status_code=502
            )

        try:
            data = r.json()
        except ValueError:
            return JSONResponse(
                {"ok": False, "reason": "error", "bookletUrl": None},
                status_code=502
            )

        lines = []
        all_booklet_urls = {}

        for item in data.get("Lines", []):
            line = item.get("Line", {})
            line_code = str(line.get("LineCode", ""))
            direction = str(item.get("Direction", ""))
            wait = item.get("WaitMessage")

            # Traffic bulletins dettagliati
            bulletins = []
            for b in item.get("TrafficBulletins", []):
                bulletins.append({
                    "title": b.get("Title", ""),
                    "body": b.get("Body", ""),
                    "publicationDate": b.get("PublicationDate"),
                    "expirationDate": b.get("ExpirationaDate"),  # typo nell'API ATM
                })

            lines.append({
                "code": line_code,
                "description": str(line.get("LineDescription", "")),
                "direction": direction,
                "wait": wait,
                "bulletins": bulletins,  # ora array di oggetti completi
                "bulletinsCount": len(bulletins),
            })

            # BookletUrl per ogni linea
            if item.get("BookletUrl"):
                all_booklet_urls[f"{line_code}_{direction}"] = item["BookletUrl"]

        # Per compatibilità: primo bookletUrl disponibile
        first_booklet = next(iter(all_booklet_urls.values()), None)

        return JSONResponse({
            "ok": True,
            "updatedAt": time.time(),
            "lines": lines,
            "bookletUrl": first_booklet,
            "bookletUrls": all_booklet_urls,  # tutti i PDF per linea+direction
        })

@app.get("/orari/{stop_id}/{line_code}/{direction}")
@app.get("/orario/{stop_id}/{line_code}/{direction}")  # alias singular
async def get_orari(stop_id: str, line_code: str, direction: str):
    """Get timetable (orari di passaggio) for a specific stop, line, and direction."""
    if not stop_id.isdigit() or not (3 <= len(stop_id) <= 7):
        return JSONResponse(
            {"ok": False, "reason": "unsupported", "timetable": None},
            status_code=400
        )
    # Allow alphanumeric line codes (e.g., NM2, Q44, 44, etc.)
    if not line_code or not all(c.isalnum() for c in line_code):
        return JSONResponse(
            {"ok": False, "reason": "invalid_line", "timetable": None},
            status_code=400
        )
    if direction not in ("1", "2"):
        return JSONResponse(
            {"ok": False, "reason": "invalid_direction", "timetable": None},
            status_code=400
        )

    async with AsyncSession(impersonate="chrome") as session:
        session.headers.update({
            "Referer": f"{BASE}/",
            "Accept": "application/json, text/plain, */*",
        })

        try:
            r = await session.get(
                f"{TP_API}/tpl/stops/{stop_id}/timetable/line/{line_code}/dir/{direction}",
                timeout=10
            )
        except Exception as e:
            return JSONResponse(
                {"ok": False, "reason": "unreachable", "timetable": None, "error": str(e)},
                status_code=502
            )

        if r.status_code == 403:
            return JSONResponse(
                {"ok": False, "reason": "blocked", "timetable": None},
                status_code=403
            )
        if r.status_code == 404:
            return JSONResponse(
                {"ok": False, "reason": "not_found", "timetable": None},
                status_code=404
            )
        if r.status_code >= 400:
            return JSONResponse(
                {"ok": False, "reason": "error", "timetable": None},
                status_code=502
            )

        try:
            data = r.json()
        except ValueError:
            return JSONResponse(
                {"ok": False, "reason": "error", "timetable": None, "raw": r.text[:500]},
                status_code=502
            )

        # Handle case where API returns error/None
        if not isinstance(data, dict):
            return JSONResponse(
                {"ok": False, "reason": "error", "timetable": None, "raw": str(data)[:500]},
                status_code=502
            )

        # Parse timetable data - ATM API returns TimeSchedules with DayType and Schedule
        timetable = []
        time_schedules = data.get("TimeSchedules") or []

        for day_schedule in time_schedules:
            day_type = day_schedule.get("DayType", {}).get("DayTypeDescription", "")
            schedule = day_schedule.get("Schedule", [])

            for hour_entry in schedule:
                hour = hour_entry.get("Hour")
                schedule_detail = hour_entry.get("ScheduleDetail", "").strip()

                if schedule_detail:
                    # Parse minutes from space-separated string like "03  14  24  35  45  57"
                    minutes = [m for m in schedule_detail.split() if m]
                    for minute in minutes:
                        timetable.append({
                            "dayType": day_type,
                            "time": f"{hour:02d}:{minute}",
                            "destination": data.get("DescOrario", ""),
                            "notes": data.get("Notes", ""),
                        })

        return JSONResponse({
            "ok": True,
            "updatedAt": time.time(),
            "stopId": stop_id,
            "lineCode": line_code,
            "direction": direction,
            "timetable": timetable,
        })

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)