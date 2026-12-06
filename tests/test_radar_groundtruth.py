"""Radar detector against the hand-checked labels in groundtruth/radar/.

Needs the recordings (data/raw/, not committed): a label file whose video is
missing is skipped. Run on devbox with `uv run pytest`.

BASELINE holds the current result per recording. A change that makes any
number worse fails; when a change improves them, lower the baseline in the
same commit. The goal is 0 false positives and 0 visible dots missed.
"""

from pathlib import Path

import pytest

from efootball_tracking import groundtruth as gt

STEMS = sorted(p.stem for p in gt.GT_DIR.glob("*.json"))

# stem: (radar_wrong, false_positives, missed_visible, err_mean_px, err_max_px)
BASELINE = {
    "2026-12-05_15-26-09": (0, 1, 0, 0.45, 1.5),  # BAR x MUN, cyan / magenta
    # +1 FP accepted with the ball-carrier dot (radar._carrier): a carrier 4.6 px
    # off the ball centre; the same change recovers several carriers labelled occluded.
    "2026-12-05_15-42-44": (0, 4, 5, 0.10, 1.6),  # VNZ x IRN, dark / light grey, corner
    "2026-12-05_15-44-38": (0, 6, 3, 0.15, 2.8),  # BUR x GRF, claret / gold, corner
    # AVI x UDI full match. FPs: 3D striped Udinese shirts through the panel (44941,
    # 56448, 56504), navy dots under white ones read as white, 1 ball-carrier dot.
    "2026-12-05_15-50-45": (0, 12, 5, 0.05, 1.0),  # AVI x UDI, dark navy / white
}


@pytest.mark.parametrize("stem", STEMS)
def test_labels_consistent(stem):
    assert gt.check(gt.load(stem)) == []


@pytest.mark.parametrize("stem", STEMS)
def test_detector_not_worse_than_baseline(stem):
    labels = gt.load(stem)
    if not Path(labels["video"]).exists():
        pytest.skip(f"recording {labels['video']} not present")
    results = gt.evaluate(stem)
    if not results:
        pytest.skip("no reviewed frames")
    s = gt.summarize(results)
    radar_wrong, fp, missed, err_mean, err_max = BASELINE.get(stem, (0, 0, 0, 1.0, 2.5))
    failures = [f"frame {r.frame}: radar_ok={r.radar_ok} fp={r.fp} missed={r.fn_visible}"
                for r in results if not r.radar_ok or r.fp or r.fn_visible]
    detail = f"{s}\n" + "\n".join(failures)
    assert s["radar_wrong"] <= radar_wrong, detail
    assert s["false_positives"] <= fp, detail
    assert s["missed_visible"] <= missed, detail
    if s["matched"]:
        assert s["err_mean_px"] <= err_mean, detail
        assert s["err_max_px"] <= err_max, detail
