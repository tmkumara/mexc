import hashlib, json, threading, http.client, time
from datetime import datetime, timezone
import pytest
from mexc_scanner import dashboard_v2 as d

@pytest.fixture
def server(tmp_path, monkeypatch):
    salt=b"0123456789abcdef"
    digest=hashlib.scrypt(b"test-password",salt=salt,n=16384,r=8,p=1).hex()
    monkeypatch.setattr(d,"HASH",salt.hex()+":"+digest)
    monkeypatch.setattr(d,"USER","operator")
    monkeypatch.setattr(d,"STATE",tmp_path)
    monkeypatch.setenv("MEXC_DASHBOARD_ORIGIN","https://test.invalid")
    d.SESSIONS.clear(); d.FAIL.clear()
    (tmp_path/"summary.json").write_text(json.dumps({"as_of":datetime.now(timezone.utc).isoformat(),"dashboard_candles":{"BTC_USDT":[["2026-01-01T00:00:00+00:00","1","2","1","2"]]}}))
    srv=d.ThreadingHTTPServer(("127.0.0.1",0),d.Handler)
    thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
    def request(path,body=None,cookie=None,origin="https://test.invalid"):
        c=http.client.HTTPConnection("127.0.0.1",srv.server_port,timeout=5)
        headers={"Origin":origin,"Content-Type":"application/json"}
        if cookie:headers["Cookie"]=cookie
        try:
            c.request("GET" if body is None else "POST","/dashboard/api/"+path,None if body is None else json.dumps(body),headers)
            r=c.getresponse();return r.status,dict(r.getheaders()),json.loads(r.read())
        finally:c.close()
    yield request
    srv.shutdown();srv.server_close();thread.join();d.SESSIONS.clear();d.FAIL.clear()

def login(server):
    status,h,_=server("login",{"username":"operator","password":"test-password"})
    assert status==200
    assert all(x in h["Set-Cookie"] for x in ("HttpOnly","Secure","SameSite=Strict"))
    return h["Set-Cookie"].split(";")[0]

def test_unauthorized(server):
    for path in ("data","chart","journal"):
        assert server(path)[0]==401

def test_login_logout_chart(server):
    cookie=login(server)
    assert server("data",cookie=cookie)[0]==200
    assert server("chart?symbol=BTC_USDT",cookie=cookie)[2]["candles"]
    assert server("chart?symbol=../bad",cookie=cookie)[0]==400
    assert server("logout",{},cookie)[0]==200
    assert server("data",cookie=cookie)[0]==401

def test_origin_and_password(server):
    assert server("login",{},origin="https://wrong.invalid")[0]==403
    assert server("login",{"username":"operator","password":"wrong"})[0]==401

def test_expiry(server):
    cookie=login(server)
    d.SESSIONS[cookie.split("=",1)[1]]=time.time()-1
    assert server("data",cookie=cookie)[0]==401

def test_journal(server):
    cookie=login(server)
    row={"id":"test","symbol":"BTC_USDT","closed_at":"2026-01-01T00:00:00+00:00","gross_pnl":"10","fees":"1","funding":"-2"}
    assert server("journal",row,cookie)[2]["net_pnl"]=="7"
    assert server("journal",row,cookie)[0]==400
    assert server("journal",{},cookie)[0]==400
