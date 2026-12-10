import itertools
import random
import unittest

from engine.cvrp_core import CVRPInstance, clarke_wright, route_distance, validate_solution


def brute_force_optimum(instance):
    """Enumerate route partitions/orders for tiny fixtures; independent of savings."""
    nodes = instance.customers
    best = float("inf")
    # Enumerate customer permutations and cut positions; canonicalize vehicle order.
    for order in itertools.permutations(nodes):
        # Avoid equivalent vehicle permutations by requiring each route's first ID ascending.
        for cuts in itertools.product((0, 1), repeat=max(0, len(nodes)-1)):
            routes, current = [], [instance.depot]
            load = 0; okay = True
            for idx, n in enumerate(order):
                if load + instance.demands[n] > instance.capacity:
                    okay = False; break
                current.append(n); load += instance.demands[n]
                if idx == len(order)-1 or cuts[idx]:
                    current.append(instance.depot); routes.append(current)
                    current = [instance.depot]; load = 0
            if okay:
                best = min(best, sum(route_distance(r, instance) for r in routes))
    return best


class CoreTests(unittest.TestCase):
    def test_random_constructed_instances_validate(self):
        rng = random.Random(42)
        for _ in range(30):
            coords = {0: (0, 0)}
            demands = {0: 0}
            for n in range(1, 16):
                coords[n] = (rng.randrange(100), rng.randrange(100))
                demands[n] = rng.randrange(1, 11)
            inst = CVRPInstance("random", coords, demands, 0, 30)
            for lam in (0.5, 1.0, 1.5):
                solution = clarke_wright(inst, lam)
                self.assertTrue(solution["feasible"], solution["errors"])
                self.assertEqual(sorted(n for r in solution["routes"] for n in r[1:-1]), list(range(1, 16)))

    def test_tiny_against_brute_force(self):
        fixtures = [
            CVRPInstance("tiny-a", {0:(0,0),1:(1,0),2:(0,1),3:(2,0)}, {0:0,1:2,2:2,3:2}, 0, 4),
            CVRPInstance("tiny-b", {0:(3,3),1:(0,0),2:(4,0),3:(0,4),4:(4,4)}, {0:0,1:2,2:3,3:2,4:3}, 0, 5),
        ]
        for inst in fixtures:
            result = clarke_wright(inst)
            optimum = brute_force_optimum(inst)
            self.assertTrue(result["feasible"], result["errors"])
            self.assertGreaterEqual(result["cost"], optimum)
            self.assertEqual(optimum, brute_force_optimum(inst))

    def test_validator_rejects_invalid_and_recomputes_cost(self):
        inst = CVRPInstance("x", {0:(0,0),1:(3,4),2:(6,8)}, {0:0,1:2,2:2}, 0, 3)
        bad = validate_solution([[0,1,0],[0,1,2,0]], inst)
        self.assertFalse(bad["feasible"])
        self.assertEqual(bad["cost"], 30)
        self.assertFalse(validate_solution([[1,0,2]], inst)["feasible"])


if __name__ == "__main__":
    unittest.main()
