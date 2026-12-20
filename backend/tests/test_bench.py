"""The benchmark's own judgement must be right: a checker that always passes proves nothing."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("bench", Path(__file__).resolve().parents[2] / "benchmarks" / "bench.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


def test_percentiles_are_measured_values():
    values = [float(n) for n in range(1, 21)]
    assert (bench.percentile(values, 50), bench.percentile(values, 90), bench.percentile(values, 95)) == (10, 18, 19)
    assert bench.percentile([], 50) is None


def test_checks_fail_when_the_outcome_is_wrong():
    assert bench.check({"reply_has": "mango"}, 200, None, "Mango.") == ""
    assert bench.check({"reply_has": "mango"}, 200, None, "I don't know")
    assert bench.check({"get": "/x", "status": 401}, 200, [], "")
    assert bench.check({"get": "/x", "count": 0}, 200, [1], "")
    assert bench.check({"get": "/x", "lacks": "9000"}, 200, ["Rent is 9000"], "")
    assert bench.check({"get": "/x", "json": "agents", "equals": []}, 200, {"agents": [1]}, "")
