import pandas as pd

from efootball_tracking import match_checks


def test_goal_is_dated_at_the_radar_cut_before_the_new_score():
    ball = pd.DataFrame({"segment": [0, 0, 1, 1, 2], "t": [10.0, 20.0, 30.0, 40.0, 100.0]})
    assert match_checks.goal_moment(ball, 45.0) == 40.0      # read 5 s after the cut
    assert match_checks.goal_moment(ball, 99.0) == 99.0      # no cut within GOAL_LOOKBACK_S: keep the read
    assert match_checks.goal_moment(ball, 5.0) == 5.0        # nothing before it


def test_score_notes_without_the_full_time_screen():
    from efootball_tracking import gamestats, hud

    full = gamestats.Screen("full", 970.0, 0, 3, [])
    half = gamestats.Screen("half", 528.0, 0, 1, [])
    quit_at_88 = [hud.Read(900.0, 5265.0, 0, 1), hud.Read(926.0, 5309.0, 0, 2), hud.Read(930.0, None, None, None)]
    assert match_checks.score_notes([half, full], quit_at_88) == []
    [note] = match_checks.score_notes([half], quit_at_88)
    assert "88', 0 x 2" in note
    clip = [hud.Read(70.0, 600.0, 1, 0)]
    assert match_checks.score_notes([], clip) == ["Sem placar final: a gravação não tem a tela de fim de jogo."]
