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
        self.assertEqual(colors, [blue, nsp.BLACK])   # ACK at app time 2.5 s: path cut
        times = [e.get("nanoseconds", 0) for e in doc["events"]]
        self.assertEqual(times, sorted(times))
        self.assertEqual(len(doc["nodes"]), 6 + nsp.POOL)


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
