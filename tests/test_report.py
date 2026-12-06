import numpy as np

from efootball_tracking import report


def test_pack_is_little_endian_decimetres_team_a_then_b():
    players = np.zeros((1, 22, 2))
    players[0, 0] = (1.04, 34.0)        # team "a" role 1
    players[0, 11] = (104.96, 0.05)     # team "b" role 1
    blob = report._pack(players)[0]
    assert len(blob) == 88
    v = np.frombuffer(blob, "<i2").reshape(22, 2)
    assert v[0].tolist() == [10, 340]
    assert v[11].tolist() == [1050, 0]
