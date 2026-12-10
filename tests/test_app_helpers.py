"""Exercise pure helpers from app.py without importing optional UI packages."""
import ast
import csv
import io
import unittest
from dataclasses import replace
from pathlib import Path

from engine.cvrp_core import CVRPInstance, clarke_wright

TREE = ast.parse(Path("app.py").read_text(encoding="utf-8"))


def load_function(name, namespace):
    node = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app.py", "exec"), namespace)
    return namespace[name]


class AppHelperTests(unittest.TestCase):
    def test_bad_csv_returns_plain_english_error(self):
        f = load_function("csv_instance", {"csv": csv, "io": io, "CVRPInstance": CVRPInstance})
        with self.assertRaisesRegex(ValueError, "CSV needs id, x, y, demand, and capacity columns"):
            f(b"hello,world\na,b\n", "unusual-name.bin")

    def test_no_change_scenario_reproduces_baseline(self):
        f = load_function("derive_scenario", {"CVRPInstance": CVRPInstance})
        base = CVRPInstance("base", {1:(0,0), 2:(3,4), 3:(4,4)}, {1:0, 2:2, 3:3}, 1, 5)
        same = f(base, base.capacity, 1.0, [], [])
        self.assertEqual(same.coordinates, base.coordinates)
        self.assertEqual(same.demands, base.demands)
        self.assertEqual(same.capacity, base.capacity)
        self.assertEqual(clarke_wright(same)["cost"], clarke_wright(base)["cost"])
        self.assertEqual(clarke_wright(same)["routes"], clarke_wright(base)["routes"])


if __name__ == "__main__":
    unittest.main()
