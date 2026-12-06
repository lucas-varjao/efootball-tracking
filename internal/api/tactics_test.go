package api_test

import (
	"encoding/binary"
	"encoding/hex"
	"fmt"
	"io"
	"net/http"
	"strings"
	"testing"
)

// frameRow inserts a frame whose player i (0..21) stands at (base+i, -base-i)
// decimetres, so the decoded metres are known without repeating the decoder.
func frameRow(matchID string, t float64, half int, possession string, dead int, ball string, base int16) string {
	blob := make([]byte, 0, 88)
	for i := int16(0); i < 22; i++ {
		blob = binary.LittleEndian.AppendUint16(blob, uint16(base+i))
		blob = binary.LittleEndian.AppendUint16(blob, uint16(-(base + i)))
	}
	return fmt.Sprintf(`INSERT INTO frames VALUES ('%s', %g, %d, '%s', %d, %s, X'%s')`,
		matchID, t, half, possession, dead, ball, hex.EncodeToString(blob))
}

func body(t *testing.T, url string, want int) string {
	t.Helper()
	res, err := http.Get(url)
	if err != nil {
		t.Fatal(err)
	}
	defer res.Body.Close()
	b, err := io.ReadAll(res.Body)
	if err != nil {
		t.Fatal(err)
	}
	if res.StatusCode != want {
		t.Fatalf("GET %s: status %d, want %d (%s)", url, res.StatusCode, want, b)
	}
	return string(b)
}

func TestReportTacticalData(t *testing.T) {
	srv := server(t,
		`INSERT INTO clock VALUES ('m1', 12.5, 0, 0, 0)`,
		`INSERT INTO clock VALUES ('m1', 40, 25, 1, 0)`,
		`INSERT INTO sequences VALUES ('m1', 0, 'a', 1, 10, 18.5, 'recovery', 'loss', 30, 20, 70.5, 12, 80, 3)`,
		`INSERT INTO events VALUES ('m1', 0, 11, 1, 0, 'a', 'pass', 4, 9, 31, 21, 40, 25)`,
		`INSERT INTO events VALUES ('m1', 1, 40, 1, NULL, 'a', 'goal', NULL, NULL, NULL, NULL, NULL, NULL)`,
		`INSERT INTO team_metrics VALUES ('m1', 'a', 0, 'all', 'pass_accuracy', 0.8)`,
		`INSERT INTO team_metrics VALUES ('m1', 'a', 1, 'trans_in', 'press_time', 4.5)`,
	)
	var got map[string]any
	get(t, srv.URL+"/api/matches/m1", 200, &got)
	want := map[string]string{
		"clock":        `[map[away_goals:0 game_s:0 home_goals:0 t_s:12.5] map[away_goals:0 game_s:25 home_goals:1 t_s:40]]`,
		"sequences":    `[map[end_how:loss end_x:70.5 end_y:12 half:1 max_x:80 passes:3 seq:0 start_how:recovery start_x:30 start_y:20 t_end:18.5 t_start:10 team:a]]`,
		"events":       `[map[end_x:40 end_y:25 half:1 idx:0 role:4 seq:0 t_s:11 team:a to_role:9 type:pass x:31 y:21] map[end_x:<nil> end_y:<nil> half:1 idx:1 role:<nil> seq:<nil> t_s:40 team:a to_role:<nil> type:goal x:<nil> y:<nil>]]`,
		"team_metrics": `[map[half:0 metric:pass_accuracy phase:all team:a value:0.8] map[half:1 metric:press_time phase:trans_in team:a value:4.5]]`,
	}
	for k, w := range want {
		if g := fmt.Sprint(got[k]); g != w {
			t.Errorf("%s = %s\nwant %s", k, g, w)
		}
	}
}

func TestReportTacticalDataEmpty(t *testing.T) {
	srv := server(t)
	b := body(t, srv.URL+"/api/matches/m1", 200)
	for _, k := range []string{"clock", "sequences", "events", "team_metrics"} {
		if !strings.Contains(b, fmt.Sprintf(`"%s":[]`, k)) {
			t.Errorf("report has no %q:[] in %.200s...", k, b)
		}
	}
}

func TestFrames(t *testing.T) {
	srv := server(t,
		frameRow("m1", 10, 1, "a", 0, "10.5, 20.25", 100),
		frameRow("m1", 10.1, 1, "", 1, "NULL, NULL", -5),
		frameRow("m1", 10.2, 1, "b", 0, "7, NULL", 0),
		frameRow("m1", 200, 2, "b", 0, "1, 2", 0),
	)
	got := body(t, srv.URL+"/api/matches/m1/frames?from=10&to=10.1", 200)
	players := func(base int) string {
		var b strings.Builder
		for i := 0; i < 22; i++ {
			if i > 0 {
				b.WriteByte(',')
			}
			fmt.Fprintf(&b, "[%g,%g]", float64(base+i)/10, float64(-(base+i))/10)
		}
		return "[" + b.String() + "]"
	}
	want := `{"hz":10,"frames":[` +
		`{"t_s":10,"half":1,"possession":"a","dead":false,"ball":[10.5,20.25],"players":` + players(100) + `},` +
		`{"t_s":10.1,"half":1,"possession":"","dead":true,"ball":null,"players":` + players(-5) + `}]}` + "\n"
	if got != want {
		t.Fatalf("frames =\n%s\nwant\n%s", got, want)
	}

	// A ball with only one coordinate is not a ball.
	if g := body(t, srv.URL+"/api/matches/m1/frames?from=10.2&to=10.2", 200); !strings.Contains(g, `"ball":null`) {
		t.Fatalf("half-known ball = %.120s", g)
	}
	if g := body(t, srv.URL+"/api/matches/m1/frames?from=10&to=130", 200); strings.Contains(g, `"t_s":200`) {
		t.Fatalf("frame past the range returned: %.120s", g)
	}
}

func TestFramesEmptyRange(t *testing.T) {
	srv := server(t, frameRow("m1", 10, 1, "a", 0, "NULL, NULL", 0))
	if g := body(t, srv.URL+"/api/matches/m1/frames?from=50&to=60", 200); g != `{"hz":10,"frames":[]}`+"\n" {
		t.Fatalf("body = %q", g)
	}
}

func TestFramesRejects(t *testing.T) {
	srv := server(t)
	for _, q := range []string{
		"from=0&to=120.5", // span over the limit
		"from=60&to=50",   // to < from
		"from=a&to=5",
		"from=0&to=",
		"to=5",
		"from=NaN&to=5",
		"from=0&to=Inf",
	} {
		body(t, srv.URL+"/api/matches/m1/frames?"+q, 400)
	}
	body(t, srv.URL+"/api/matches/m1/frames?from=0&to=120", 200) // exactly the limit
	body(t, srv.URL+"/api/matches/nope/frames?from=0&to=10", 404)
}
