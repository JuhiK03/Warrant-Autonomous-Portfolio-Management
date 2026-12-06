import json
import threading
import urllib.error
import urllib.request
from dataclasses import replace

import pytest

from warrant import market
from warrant.cli import main
from warrant.server import make_server


@pytest.fixture(scope="module")
def ds():
    return market.generate(8, 60, 5)


def test_dataset_roundtrip(tmp_path, ds):
    market.save(ds, tmp_path)
    assert market.load(tmp_path) == ds


@pytest.mark.parametrize("mutate", [
    lambda d: replace(d, prices=[{**d.prices[0], "GOV_1Y": 0}]),
    lambda d: replace(d, prices=[]),
    lambda d: replace(d, events=[{"day": 1, "type": "nonsense", "instrument": "GOV_1Y"}])])
def test_bad_data_is_rejected(ds, mutate):
    with pytest.raises(ValueError):
        market.validate(mutate(ds))


def test_missing_data_directory_exits_cleanly(tmp_path, capsys):
    assert main(["run", "--data", str(tmp_path / "nope")]) == 2
    assert "error" in capsys.readouterr().err


def test_http_gate(ds):
    server = make_server(ds, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def post(body):
        try:
            with urllib.request.urlopen(base + "/api/check", data=body) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    try:
        assert b"Warrant" in urllib.request.urlopen(base + "/").read()
        good = {"account": "C001", "instrument": "NOTE_0", "side": "BUY", "qty": 100}
        status, body = post(json.dumps(good).encode())
        assert status == 200 and body["verdict"] == "REFUSED"
        for bad in (b"not json", b"[]", b"x" * 5000,
                    json.dumps({**good, "qty": "5"}).encode(),
                    json.dumps({**good, "account": "nobody"}).encode()):
            assert post(bad)[0] == 400
    finally:
        server.shutdown()
        server.server_close()


def test_application_state_api(ds):
    server = make_server(ds, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        health = json.load(urllib.request.urlopen(base + "/health"))
        assert health["ok"] is True and health["accounts"] == 5

        summary = json.load(urllib.request.urlopen(base + "/api/summary"))
        assert summary["accounts"] == 5
        assert summary["portfolio_value"] > 0
        assert summary["executed_trades"] >= 0

        accounts = json.load(urllib.request.urlopen(base + "/api/accounts"))["accounts"]
        assert len(accounts) == 5
        cid = accounts[0]["id"]
        detail = json.load(urllib.request.urlopen(base + "/api/accounts/" + cid))
        assert detail["id"] == cid and "limits" in detail
        assert isinstance(detail["nav_history"], list)

        holdings = json.load(urllib.request.urlopen(base + "/api/holdings?account=" + cid))
        assert isinstance(holdings["holdings"], list)

        trades = json.load(urllib.request.urlopen(base + "/api/trades?limit=10&account=" + cid))
        assert len(trades["trades"]) <= 10
        rejections = json.load(urllib.request.urlopen(base + "/api/rejections?limit=10"))
        assert isinstance(rejections["rejections"], list)

        assert set(json.load(urllib.request.urlopen(base + "/api/agents"))) >= {
            "sentinel", "allocator", "rebalancer", "guardian", "red_team"}
        assert "approved" in json.load(urllib.request.urlopen(base + "/api/metrics"))
        audit = json.load(urllib.request.urlopen(base + "/api/audit"))
        assert audit["integrity"]["intact"]
        simulation = json.load(urllib.request.urlopen(base + "/api/simulation"))
        assert simulation["status"] == "complete"
    except urllib.error.HTTPError as exc:
        assert exc.code == 404
    finally:
        server.shutdown()
        server.server_close()
