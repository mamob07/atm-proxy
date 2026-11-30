# requirements.txt
# curl_cffi==0.8.1
# fastapi==0.115.0
# uvicorn==0.32.0

import asyncio
from curl_cffi.requests import AsyncSession
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

app = FastAPI()
BASE = "https://giromilano.atm.it"
TP_API = f"{BASE}/proxy.tpportal/api/tpportal"

@app.get("/arrivi/{stop_id}")
async def get_arrivi(stop_id: str):
    if not stop_id.isdigit() or not (3 <= len(stop_id) <= 7):
        return JSONResponse({"ok": False, "reason": "unsupported", "bookletUrl": None}, status_code=400)
    
    async with AsyncSession(impersonate="chrome") as session:
        session.headers.update({
            "Referer": f"{BASE}/",
            "Accept": "application/json, text/plain, */*",
        })
        
        try:
            r = await session.get(f"{TP_API}/tpl/stops/{stop_id}/linesummary", timeout=10)
        except Exception as e:
            return JSONResponse({"ok": False, "reason": "unreachable", "bookletUrl": None}, status_code=502)
        
        if r.status_code == 403:
            return JSONResponse({"ok": False, "reason": "blocked", "bookletUrl": None}, status_code=403)
        if r.status_code == 404:
            return JSONResponse({"ok": False, "reason": "not_found", "bookletUrl": None}, status_code=404)
        if r.status_code >= 400:
            return JSONResponse({"ok": False, "reason": "error", "bookletUrl": None}, status_code=502)
        
        try:
            data = r.json()
        except ValueError:
            return JSONResponse({"ok": False, "reason": "error", "bookletUrl": None}, status_code=502)
        
        # Trasforma nel formato che l'app si aspetta
        lines = []
        booklet_url = None
        
        # L'endpoint linesummary restituisce struttura diversa
        for item in data.get("Lines", []):
            line = item.get("Line", {})
            lines.append({
                "code": str(line.get("LineCode", "")),
                "description": str(line.get("LineDescription", "")),
                "direction": str(item.get("Direction", "")),
                "wait": item.get("WaitMessage"),
                "bulletins": len(item.get("TrafficBulletins", [])),
            })
            # Prendi il primo BookletUrl disponibile
            if booklet_url is None and item.get("BookletUrl"):
                booklet_url = item["BookletUrl"]
        
        return JSONResponse({
            "ok": True,
            "updatedAt": asyncio.get_event_loop().time(),
            "lines": lines,
            "bookletUrl": booklet_url
        })

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
