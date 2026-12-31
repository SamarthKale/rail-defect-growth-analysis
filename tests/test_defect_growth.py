import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from dataclasses import replace

import numpy as np

from defect_growth import config as C
from defect_growth.benchmark import one
from defect_growth.engine import _logcdf, analyse, recorded_defects
from defect_growth.recording import RecordingError, dump, parse
from defect_growth.server import start
from defect_growth.service import Service
from defect_growth.simulate import CONDITIONS, World, condition, make

SMALL = World(km=20.0)


def flaw_set(levels, gmt=(0, 8, 16, 24), shift=(0, 0, 0, 0), gain=(0, 0, 0, 0)):
    """A tiny hand-made section: a weld every 200 m and one mark at 1,050 m with the given echo heights."""
    out = []
    for i, v in enumerate(levels):
        up = 10 ** (gain[i] / 20)
        rows = [f"1,{x + shift[i]:.2f},weld,,,,{50 * up:.2f}" for x in range(0, 2001, 200)] + [f"1,{333 + shift[i] + i * 40:.2f},echo,LH,0,30,25"]
        if v:
            rows.append(f"1,{1050 + shift[i]:.2f},echo,RH,70C-F,12,{v * up:.2f}")
        out.append(parse(f"# date=2026-0{i + 1}-01\n# gmt={gmt[i]}\nblock,chainage_m,kind,rail,probe,depth_mm,echo_pct\n" + "\n".join(rows), f"run{i}"))
    return out


def spot(res):
    return int(np.flatnonzero(res.runs[-1].key == 5 + 1)[0])


class Engine(unittest.TestCase):
    def test_growing_beats_steady_with_same_latest_echo(self):
        g, s = analyse(flaw_set([22, 28, 36, 45])), analyse(flaw_set([45, 44, 46, 45]))
        self.assertEqual((g.status[spot(g)], s.status[spot(s)]), ("Growing", "Steady"))
        self.assertGreater(g.s["worsens"][spot(g)], 2 * s.s["worsens"][spot(s)])

    def test_position_shift_is_removed(self):
        r = analyse(flaw_set([22, 28, 36, 45], shift=(4, -3, 5, 0)))
        self.assertEqual((~np.isnan(r.M[spot(r)])).sum(), 4)
        self.assertLess(np.abs(r.after).max(), .02)

    def test_machine_setting_is_removed(self):
        r = analyse(flaw_set([40, 40, 40, 40], gain=(-5, -3, -1, 0)))
        self.assertEqual(r.status[spot(r)], "Steady")
        self.assertTrue(np.allclose(r.M[spot(r)], 20 * np.log10(40), atol=.1))

    def test_action_level_is_never_hidden_in_the_list(self):
        r = analyse(flaw_set([30, 40, 50, 70])); i = spot(r)
        self.assertTrue(r.action[i]); self.assertNotIn(i, r.order)

    def test_missing_echo_counts_as_weak_not_zero(self):
        r = analyse(flaw_set([None, None, 24, 34])); i = spot(r)
        self.assertEqual(r.status[i], "Growing"); self.assertTrue(np.isfinite(r.s["worsens"][i]))

    def test_run_order_does_not_matter(self):
        a = flaw_set([22, 28, 36, 45])
        self.assertTrue(np.allclose(analyse(a).s["worsens"], analyse(a[::-1]).s["worsens"]))

    def test_logcdf(self):
        self.assertTrue(np.allclose(np.exp(_logcdf(np.array([-2, 0, 1.0]))), [.02275, .5, .84134], atol=1e-4))

    def test_same_seed_same_answer(self):
        a, b = analyse(make(SMALL, 4)[0]), analyse(make(SMALL, 4)[0])
        self.assertTrue((a.order == b.order).all())

    def test_lines_up_within_target(self):
        r = analyse(make(World(km=60.0), 7)[0])
        self.assertLess(np.percentile(np.abs(r.after), 95), .3)

    def test_beats_simple_lists(self):
        got = {}
        for s in range(12):
            _, h, _ = one(World(), 100 + s, [50])
            for k, v in h.items():
                got[k] = got.get(k, 0) + v[0]
        self.assertGreater(got["Comparing all runs"], 1.5 * max(got["Latest echo only"], got["Change since last run"]))


class RecordedDefects(unittest.TestCase):
    """If the tester recorded a defect, the program must show it. Every time."""

    def check(self, runs, level=60.0):
        lv = 20 * np.log10(level); res = analyse(runs, level_db=lv); rows = recorded_defects(res, lv)
        want = {(r, int(e)) for r, q in enumerate(res.runs) for e in np.flatnonzero(q.db >= lv)}
        shown = [m for w in rows for m in w["members"]]
        self.assertEqual(want - set(shown), set()); self.assertEqual(len(shown), len(set(shown)))
        for w in rows:
            for r, e in w["members"]:
                self.assertEqual(w["readings"][r], res.runs[r].db[e])
        return len(want)

    def test_none_is_ever_lost(self):
        n = 0
        for i in range(60):
            name, ch = CONDITIONS[i % len(CONDITIONS)]
            n += self.check(make(replace(condition(ch), km=60.0), 700 + i)[0])
        self.assertGreater(n, 3000)

    def test_any_level(self):
        for lv in (20, 35, 60, 80, 100):
            self.check(make(SMALL, 5)[0], lv)

    def test_kept_when_runs_do_not_line_up(self):
        self.check(flaw_set([70, 80, None, 30], shift=(400, -900, 0, 0)))

    def test_marking_harmless_does_not_hide_it(self):
        s = Service(tempfile.mkdtemp()); d = s.defects(); i = next(r["id"] for r in d["rows"] if r["state"] == "now")
        s.set_mark(i, "Harmless"); self.assertEqual(s.defects()["rows"], d["rows"]); self.assertEqual(d["high"], d["shown"])


class Files(unittest.TestCase):
    def test_round_trip(self):
        runs = make(SMALL, 2)[0]
        a, b = analyse(runs), analyse([parse(dump(r), r.name) for r in runs])
        self.assertEqual(len(a.order), len(b.order))
        self.assertTrue(np.allclose(a.s["worsens"][a.order[:20]], b.s["worsens"][b.order[:20]], atol=.03))

    def test_clear_messages(self):
        head = "# date=2026-01-01\n# gmt=1\nblock,chainage_m,kind,rail,probe,depth_mm,echo_pct\n"
        for text, words in [("a,b\n1,2", "date="), ("# date=x\n# gmt=abc\n", "number"), ("# date=x\n# gmt=1\nblock\n1", "missing column"),
                            (head + "1,abc,echo,LH,0,3,30", "row 1"), (head + "1,5,echo,XX,0,3,30", "row 1"), (head + "1,5,echo,LH,0,3,300", "row 1"),
                            (head + "1,nan,echo,LH,0,3,30", "row 1"), (head + "1,5,echo,LH,0,3,30", "at least two welds"), (head, "no echoes")]:
            with self.assertRaises(RecordingError) as e:
                parse(text, "f.csv")
            self.assertIn(words, str(e.exception))

    def test_one_run_or_same_gmt(self):
        a = flaw_set([22, 28])
        with self.assertRaises(RecordingError):
            analyse(a[:1])
        with self.assertRaises(RecordingError):
            analyse([a[0], replace(a[1], gmt=0.0)])


class Register(unittest.TestCase):
    def test_harmless_leaves_list_and_is_remembered(self):
        d = tempfile.mkdtemp(); s = Service(d); i = s.report(5)["spots"][0]["id"]
        s.set_mark(i, "Harmless"); self.assertNotIn(i, [q["id"] for q in s.report(200)["spots"]])
        s2 = Service(d); self.assertEqual(s2.report()["hidden"], 1)
        s2.set_mark(i, ""); self.assertEqual(s2.report(5)["spots"][0]["id"], i)

    def test_harmless_returns_if_much_stronger_on_a_later_run(self):
        s = Service(tempfile.mkdtemp()); a = flaw_set([22, 24, 24, 25, 56], gmt=(0, 8, 16, 24, 32), shift=(0,) * 5, gain=(0,) * 5)
        s._use(a[:4], "loaded"); s.set_mark(spot(s.res), "Harmless"); self.assertEqual(s.hidden, 1)
        s._use(a, "loaded"); self.assertEqual(s.hidden, 0); self.assertTrue(s.mark[spot(s.res)]["changed"])

    def test_flaw_stays_listed(self):
        s = Service(tempfile.mkdtemp()); i = s.report(5)["spots"][0]["id"]; s.set_mark(i, "Flaw")
        self.assertEqual(s.report(5)["spots"][0]["mark"]["mark"], "Flaw")

    def test_damaged_register_does_not_stop_the_program(self):
        d = tempfile.mkdtemp(); Path(d, "register.json").write_text("{oops"); Service(d)


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s, _ = start(8300, tempfile.mkdtemp()); cls.p = cls.s.server_address[1]
        threading.Thread(target=cls.s.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.s.shutdown(); cls.s.server_close()

    def ask(self, method, path, body=None, **h):
        c = http.client.HTTPConnection("127.0.0.1", self.p); c.request(method, path, body, h); r = c.getresponse(); return r.status, r.read()

    def test_pages(self):
        for p in ("/", "/app.js", "/style.css", "/benchmark.json", "/api/report", "/api/defects", "/api/defects.csv", "/api/spot?id=5", "/api/list.csv?length=10"):
            self.assertEqual(self.ask("GET", p)[0], 200, p)

    def test_only_this_computer(self):
        self.assertEqual(self.s.server_address[0], "127.0.0.1")
        self.assertEqual(self.ask("GET", "/api/report", Host="evil.example")[0], 403)
        self.assertEqual(self.ask("POST", "/api/demo", "{}")[0], 403)

    def test_cannot_read_other_files(self):
        for p in ("/../service.py", "/..%2fservice.py", "/%2e%2e/service.py", "//etc/passwd"):
            self.assertEqual(self.ask("GET", p)[0], 404, p)

    def test_bad_requests(self):
        ok = {"X-Local-App": "1"}
        for p, b in (("/api/mark", '{"id":999999,"mark":"Flaw"}'), ("/api/mark", '{"id":1,"mark":"x"}'), ("/api/load", "not json"), ("/api/load", '{"files":[]}'), ("/api/load", "[]"), ("/api/level", '{"percent":5}'), ("/api/level", '{"percent":"x"}')):
            st, d = self.ask("POST", p, b, **ok); self.assertEqual(st, 400, (p, b)); self.assertIn("error", json.loads(d))
        self.assertEqual(self.ask("GET", "/api/spot?id=abc")[0], 400)


if __name__ == "__main__":
    unittest.main()
