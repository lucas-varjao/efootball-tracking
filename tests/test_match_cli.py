import pandas as pd

from efootball_tracking import match_cli


def test_goal_is_dated_at_the_radar_cut_before_the_new_score():
    ball = pd.DataFrame({"segment": [0, 0, 1, 1, 2], "t": [10.0, 20.0, 30.0, 40.0, 100.0]})
    assert match_cli._goal_moment(ball, 45.0) == 40.0      # read 5 s after the cut
    assert match_cli._goal_moment(ball, 99.0) == 99.0      # no cut within GOAL_LOOKBACK_S: keep the read
    assert match_cli._goal_moment(ball, 5.0) == 5.0        # nothing before it
