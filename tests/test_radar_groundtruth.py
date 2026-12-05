"""Radar detector against the hand-checked labels in groundtruth/radar/.

Needs the recordings (data/raw/, not committed): a label file whose video is
missing is skipped. Run on devbox with `uv run pytest`.
"""

from pathlib import Path

import pytest

from efootball_tracking import groundtruth as gt

STEMS = sorted(p.stem for p in gt.GT_DIR.glob("*.json"))
MAX_MEAN_ERR_PX = 1.0
MAX_ERR_PX = 2.5


@pytest.mark.parametrize("stem", STEMS)
def test_labels_consistent(stem):
    assert gt.check(gt.load(stem)) == []


@pytest.mark.parametrize("stem", STEMS)
def test_detector_matches_labels(stem):
    labels = gt.load(stem)
    if not Path(labels["video"]).exists():
        pytest.skip(f"recording {labels['video']} not present")
    results = gt.evaluate(stem)
    if not results:
        pytest.skip("no reviewed frames")
    s = gt.summarize(results)
    failures = [f"frame {r.frame}: radar_ok={r.radar_ok} fp={r.fp} missed={r.fn_visible}"
                for r in results if not r.radar_ok or r.fp or r.fn_visible]
    assert not failures, f"{s}\n" + "\n".join(failures)
    if s["matched"]:
        assert s["err_mean_px"] <= MAX_MEAN_ERR_PX, s
        assert s["err_max_px"] <= MAX_ERR_PX, s
