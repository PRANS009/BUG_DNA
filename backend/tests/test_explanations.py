from uuid import uuid4

from app.intelligence.root_cause import IMPACT
from app.intelligence.rules.catalog import RULES


def test_coverage():
    assert IMPACT.keys() == RULES.keys()


def test_explanation(workspace, client_for):
    (workspace / "module.py").write_text(
        "import math\ndef area(values=[]):\n return math.prod(values)"
    )
    client = client_for()
    report = client.post(
        "/api/v1/scanner/scan", json={"project_path": str(workspace)}
    ).json()
    finding = report["files"][0]["findings"][0]
    path = f"/api/v1/scanner/scan/{report['scan_id']}/findings/"
    body = client.post(path + finding["occurrence_id"] + "/explain").json()
    assert body["reference"] == "module.py:2-2"
    assert body["related_symbols"] == ["area"] and body["module_imports"] == ["math"]
    assert "omits" in body["trigger_conditions"] and "could" in body["potential_impact"]
    assert not body["runtime_observations"] and not body["ai_hypotheses"]
    assert client.post(path + str(uuid4()) + "/explain").status_code == 404
