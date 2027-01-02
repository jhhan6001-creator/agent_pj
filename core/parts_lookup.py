"""Exact MPN lookup. No network unless an administrator configures encrypted credentials."""
import csv
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time
import httpx

APPROVED = Path(__file__).resolve().parents[1] / "config" / "parts_approved.csv"

# Mouser API 약관은 응답 저장을 허용하지 않는다: 조회할 때마다 새로 묻고, 전에 저장한 행도 지운다
NO_STORE = ("mouser",)


class PartsLookup:
    def __init__(self, db, source="", auth=None, http=httpx, approved=APPROVED):
        self.db, self.source, self.auth, self.http = db,source,auth or {},http
        self.approved = {}
        self.deadline = None
        if approved.is_file():
            with approved.open(encoding="utf-8-sig") as f:
                self.approved = {r["mpn"].strip().upper():r for r in csv.DictReader(f)}
        with closing(sqlite3.connect(db)) as con, con:
            con.execute("""CREATE TABLE IF NOT EXISTS parts_cache(
            mpn TEXT, source TEXT, payload_json TEXT, fetched_at INTEGER, PRIMARY KEY(mpn, source))""")
            con.executemany("DELETE FROM parts_cache WHERE source=?", [(s,) for s in NO_STORE])

    @classmethod
    def configured(cls, settings):
        path = settings.data_dir/"parts_credentials.enc"
        if not path.is_file():
            return cls(settings.db_path)
        from .crypto_vault import Vault
        creds = json.loads(Vault(getattr(settings,"credential_master_key",""),settings.data_dir/"secrets")
                           .decrypt(path.read_text().strip()))
        return cls(settings.db_path,creds["source"],creds["auth"])

    def _json(self, method, url, **kwargs):
        if self.deadline is None:
            self.deadline = time.monotonic() + 20
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise ValueError("부품 조회 시간 초과")
        r = self.http.request(method, url, timeout=min(left,6), **kwargs)
        r.raise_for_status()
        return r.json()

    def _fetch(self, mpn):
        if self.source == "mouser":
            payload = self._json("POST", "https://api.mouser.com/api/v1/search/partnumber",
                                 params={"apiKey":self.auth["api_key"]},
                                 json={"SearchByPartRequest":{"mouserPartNumber":mpn}})
            for p in payload["SearchResults"]["Parts"]:
                if p["ManufacturerPartNumber"].upper()==mpn:
                    return p["Manufacturer"], p.get("LifecycleStatus"), p.get("Availability"), p.get("DataSheetUrl")
            return None
        if self.source not in ("digikey","nexar"):
            return None
        dk = self.source == "digikey"
        url = "https://api.digikey.com/v1/oauth2/token" if dk else "https://identity.nexar.com/connect/token"
        token = self._json("POST",url,data={"grant_type":"client_credentials",**self.auth})["access_token"]
        headers = {"Authorization":"Bearer "+token}
        if dk:
            from urllib.parse import quote
            headers["X-DIGIKEY-Client-Id"] = self.auth["client_id"]
            p = self._json("GET","https://api.digikey.com/products/v4/search/"+quote(mpn,safe="")+"/productdetails",
                           headers=headers)["Product"]
            if p["ManufacturerProductNumber"].upper()==mpn:
                return p["Manufacturer"]["Name"], p["ProductStatus"]["Status"], p.get("QuantityAvailable"), p.get("DatasheetUrl")
        else:
            query = """query($q:String!) { supSearchMpn(q:$q, limit:5) { results {
                part { mpn manufacturer { name } totalAvail bestDatasheet { url } specs { attribute { shortname } displayValue } }
            } } }"""
            res = self._json("POST","https://api.nexar.com/graphql",headers=headers,
                             json={"query":query,"variables":{"q":mpn}})
            for row in res["data"]["supSearchMpn"]["results"]:
                p = row["part"]
                if p["mpn"].upper()==mpn:
                    life = next((s["displayValue"] for s in p["specs"] if s["attribute"]["shortname"]=="lifecyclestatus"),None)
                    return p["manufacturer"]["name"],life,p.get("totalAvail"),(p.get("bestDatasheet") or {}).get("url")

    def lookup(self, mpn):
        key = mpn.strip().upper()
        if key and self.source and self.auth:
            with closing(sqlite3.connect(self.db)) as con:
                hit = None if self.source in NO_STORE else con.execute(
                    "SELECT payload_json FROM parts_cache WHERE mpn=? AND source=? AND fetched_at>?",
                    (key,self.source,time.time()-7*86400)).fetchone()
                if hit:
                    return json.loads(hit[0])
                try:
                    data = self._fetch(key)
                except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
                    data = None
                if data:
                    mfr,life,stock,url = data
                    row = dict(source=self.source,exists=True,manufacturer=mfr,lifecycle=life or "unknown",
                               stock=stock,datasheet=url or "")
                    if self.source in NO_STORE:
                        return row
                    with con:
                        con.execute("INSERT OR REPLACE INTO parts_cache VALUES (?,?,?,?)",
                                    (key,self.source,json.dumps(row),int(time.time())))
                    return row
        team = self.approved.get(key) if key else None
        return dict(source="approved" if team else "unknown",exists=bool(team),stock=None,
                    lifecycle="unknown",manufacturer=team.get("manufacturer","") if team else "",datasheet="")
