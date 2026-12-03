import json
from pathlib import Path

from tests.equivalence_scenario import run


def test_equivalent_history_matches_archived_seconds_implementation():
    baseline = json.loads(
        (Path(__file__).parent / "fixtures" / "seconds-baseline.json").read_text()
    )
    assert baseline["source_revision"] == "0c5ea51e91b0d747fed323db1d17ef592db62e5e"
    # JSON normalization changes only edge tuple/list representation.
    assert json.loads(json.dumps(run("ns"))) == baseline["observations"]
