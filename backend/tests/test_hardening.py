import sys
import threading

from app import rows as R


def test_concurrent_runs_are_correct_and_restore_the_recursion_limit():
    before = sys.getrecursionlimit()
    results = {}
    def work(n):
        lv = R.get_level(f"d{n % 5 + 1}")
        results[n] = R.run_level(lv, R.canonical_rows(lv))
    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(results) == 8 and all(r["passed"] for r in results.values())
    assert sys.getrecursionlimit() == before


def test_public_level_omits_legacy_python_fields():
    lv = dict(R.get_level("d3"))
    lv.pop("indent_cols", None)
    pub = R.public_level(lv)
    for legacy in ("expected_output", "twist_output", "predictions", "indent_cols"):
        assert legacy not in pub
    assert R.assemble(lv, R.canonical_rows(lv))
