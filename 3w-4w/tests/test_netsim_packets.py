import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import netsim_packets as nsp  # noqa: E402


class NetsimPacketsTest(unittest.TestCase):
    def test_state_at_picks_latest_change(self):
        states = {0: [(0.0, 25, 5, False), (2.0, 25, 5, True), (4.0, 25, 5, False)]}
        self.assertFalse(nsp.state_at(states, 0, 1.9)[3])
        self.assertTrue(nsp.state_at(states, 0, 2.0)[3])
        self.assertFalse(nsp.state_at(states, 0, 4.5)[3])

    def test_flight_ends_at_last_point(self):
        s = nsp.flight([(0, 0), (10, 0), (10, 10)], 1.0, [0.1, 0.05], 0.02)
        self.assertAlmostEqual(s[0][0], 1.0)
        self.assertEqual((s[-1][1], s[-1][2]), (10, 10))
        self.assertAlmostEqual(s[-1][0], 1.15)
        self.assertTrue(all(a[0] <= b[0] for a, b in zip(s, s[1:])))

    def test_add_tokens_data_and_ack(self):
        doc = {"configuration": {"max-time": 0}, "nodes": [], "events": []}
        for i, (x, y) in enumerate([(0, 50), (100, 50), (30, 20), (70, 20), (30, 50), (70, 50)]):
            doc["nodes"].append({"id": i, "position": {"x": x, "y": y, "z": 0}})
        blue = {"red": 37, "green": 137, "blue": 189}
        doc["events"] = [
            {"type": "node-transmit", "id": 2, "nanoseconds": 1_500_000_000, "color": blue},
            {"type": "node-transmit", "id": 3, "nanoseconds": 3_500_000_000, "color": nsp.GRAY},
        ]
        states = {0: [(0.0, 25, 5, False), (2.0, 25, 5, True)], 1: [(0.0, 15, 20, False)]}
        n = nsp.add_tokens(doc, states, t_comm=1.0)
        self.assertEqual(n, 2)
        colors = [e["color"] for e in doc["events"] if e["type"] == "node-color"]
        self.assertEqual(colors, [blue, nsp.LIGHT_BLACK])   # ACK at app time 2.5 s: path cut
        times = [e.get("nanoseconds", 0) for e in doc["events"]]
        self.assertEqual(times, sorted(times))
        self.assertEqual(len(doc["nodes"]), 6 + nsp.POOL)


    def test_cut_packets_by_direction(self):
        nodes = [{"id": i, "position": {"x": 10 * i, "y": 0, "z": 0}} for i in range(4)]
        doc = {"configuration": {"max-time": 0}, "nodes": nodes, "events": []}
        states = {0: [(0.0, 25, 5, False), (2.0, 25, 5, True)]}
        tx = [{"type": "node-transmit", "id": i, "nanoseconds": int(t * 1e9)} for t, i in ((1.5, 2), (1.6, 3), (3.5, 2), (3.6, 3))]
        nsp.add_tokens(doc, states, t_comm=1.0, tx=tx)
        p0 = nsp.PATH_COLORS[0]
        self.assertEqual([e["color"] for e in doc["events"] if e["type"] == "node-color"],
                         [p0, nsp.light(p0), nsp.BLACK, nsp.LIGHT_BLACK])
        self.assertNotIn(nsp.LIGHT_BLACK, (nsp.BLACK, nsp.GRAY))     # GRAY = the link while it is cut

    def test_token_is_not_reused_while_flying(self):
        # more packets in the air than POOL: P0 is slow (2.9 s per hop), then P1 starts
        doc = {"configuration": {"max-time": 0}, "nodes": [], "events": []}
        for i, (x, y) in enumerate([(0, 50), (100, 50), (30, 20), (70, 20), (30, 80), (70, 80)]):
            doc["nodes"].append({"id": i, "position": {"x": x, "y": y, "z": 0}})
        states = {0: [(0.0, 0.5, 120, False)], 1: [(0.0, 12, 25, False)]}
        tx = [{"type": "node-transmit", "id": 2 if i < 80 else 4, "nanoseconds": 1_000_000_000 + i * 10_000_000}
              for i in range(120)]
        self.assertEqual(nsp.add_tokens(doc, states, t_comm=1.0, tx=tx), 120)
        color, seen = {}, set()
        for e in doc["events"]:
            if e["type"] == "node-color":
                color[e["id"]] = e["color"]
            elif e["z"] > 0 and 30 < e["x"] < 70:
                path = 0 if e["y"] == 20 else 1
                seen.add(path)
                self.assertEqual(color[e["id"]], nsp.PATH_COLORS[path])
        self.assertEqual(seen, {0, 1})
        ids = [n["id"] for n in doc["nodes"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(set(color) <= set(ids))

    def test_tokens_of_a_closed_path_end_at_the_real_arrival(self):
        # drone ho_mbb: 0.144 s per hop in the simulation, 2.88 s on the screen; P0 is closed at 6.0 s
        def ends(closed):
            pos = [(0, 35), (100, 35), (30, 50), (70, 50), (30, 20), (70, 20)]
            doc = {"configuration": {"max-time": 0}, "events": [],
                   "nodes": [{"id": i, "position": {"x": x, "y": y, "z": 0}} for i, (x, y) in enumerate(pos)]}
            states = {0: [(0.0, 0.5, 120, False)], 1: [(0.0, 0.5, 120, False)]}
            tx = [{"type": "node-transmit", "id": i, "nanoseconds": int(t * 1e9)}
                  for t, i in ((2.0, 2), (5.0, 2), (5.9, 2), (5.95, 4), (6.05, 2))]
            nsp.add_tokens(doc, states, t_comm=1.0, tx=tx, closed=closed)
            last, start, out = {}, {}, {}
            for e in doc["events"]:
                if e["type"] == "node-color":
                    start[e["id"]] = round(e["nanoseconds"] / 1e9, 3)
                elif e["z"] < 0:
                    out[start[e["id"]]] = (round(e["nanoseconds"] / 1e9, 3),) + last[e["id"]]
                else:
                    last[e["id"]] = (e["x"], e["y"])
            return out
        self.assertEqual(ends({}), {2.0: (4.93, 100, 35), 5.0: (7.93, 100, 35), 5.9: (8.83, 100, 35),
                                    5.95: (8.88, 100, 35), 6.05: (8.98, 100, 35)})
        self.assertEqual(ends({0: 5.0}), {2.0: (4.93, 100, 35),      # gone before the close: as before
                                          5.0: (6.0, 100, 35),       # had arrived when the path was closed
                                          5.9: (6.044, 100, 35),     # arrives after the close
                                          5.95: (8.88, 100, 35),     # the other path: as before
                                          6.05: (6.194, 100, 35)})   # waited in the router queue

    def test_load_close_times(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
            f.write("t_app_s,path,label,rate_mbps,delay_ms,loss,cut\n0,0,init,20,6,0,0\n2,1,mbb_p1_open,12,25,0,0\n"
                    "5,0,mbb_p0_abandon,0.5,120,0.15,0\n")
        closed = nsp.load_close_times(f.name)
        os.remove(f.name)
        self.assertEqual(closed, {0: 5.0})

    def test_load_tx_csv(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
            f.write("t_sim_ns,node,path,data,cut\n1500000000,2,0,1,0\n1600000000,5,1,0,0\n")
        tx = nsp.load_tx(f.name)
        os.remove(f.name)
        self.assertEqual([(e["id"], e["nanoseconds"]) for e in tx], [(2, 1500000000), (5, 1600000000)])
        self.assertEqual(tx[0]["color"], nsp.PATH_COLORS[0])

    def test_ack_light_path_color(self):
        self.assertEqual(nsp.light(nsp.PATH_COLORS[0]), {"red": 146, "green": 196, "blue": 222})
        self.assertEqual(nsp.light(nsp.PATH_COLORS[1]), {"red": 250, "green": 158, "blue": 128})


if __name__ == "__main__":
    unittest.main()
