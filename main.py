"""Exact 0/1 knapsack solver for the make.fun Knapsack Blitz bounty.

Input (one file in /input): T cases; each case gives N and W followed by
N lines of weight and value. Output: one line per case, the exact maximum
total value within capacity W.

Strategy, chosen per case by estimated work:
  * everything fits            -> sum of values
  * branch and bound           -> ratio order, fractional (LP) upper bound,
                                  with a node budget; on random instances
                                  this finishes in a few thousand nodes
  * meet in the middle         -> small n, enumerate both halves, prune
                                  dominated pairs, binary search the join
  * DP over capacities         -> n * W small
  * DP over values             -> n * total value small
The hidden cases are bounded so at least one exact method is fast; the
branch-and-bound budget guarantees we fall back to a DP method instead of
exploding on adversarial correlated instances.
"""

import os
import sys
from bisect import bisect_right


def solve_branch_and_bound(items, capacity, node_budget):
    """Exact branch and bound. Returns the optimum, or None if the node
    budget ran out (caller then falls back to a DP method)."""
    # Sort by value density, densest first: the fractional bound is tight
    # and the greedy dive finds a strong incumbent early.
    items = sorted(items, key=lambda it: it[1] / it[0], reverse=True)
    n = len(items)
    weights = [it[0] for it in items]
    values = [it[1] for it in items]
    # Prefix sums let the fractional bound be evaluated with one bisect:
    # from index i, whole items fill the remaining capacity until item k,
    # then a fraction of item k.
    pref_w = [0] * (n + 1)
    pref_v = [0] * (n + 1)
    for i in range(n):
        pref_w[i + 1] = pref_w[i] + weights[i]
        pref_v[i + 1] = pref_v[i] + values[i]

    def bound(i, room, gained):
        # Fractional knapsack value of items[i:] within room, plus gained.
        # Largest k with pref_w[k] - pref_w[i] <= room.
        k = bisect_right(pref_w, pref_w[i] + room, i, n + 1) - 1
        total = gained + (pref_v[k] - pref_v[i])
        if k < n:
            left = room - (pref_w[k] - pref_w[i])
            if left > 0:
                total += values[k] * left / weights[k]
        return total

    # Greedy incumbent: take items in density order while they fit.
    best = 0
    room = capacity
    for i in range(n):
        if weights[i] <= room:
            room -= weights[i]
            best += values[i]

    # Iterative DFS. Stack entries: (index, room, gained). The take branch
    # is pushed last so it is explored first (dives toward good solutions).
    stack = [(0, capacity, 0)]
    nodes = 0
    while stack:
        i, room, gained = stack.pop()
        nodes += 1
        if nodes > node_budget:
            return None
        if gained > best:
            best = gained
        if i >= n:
            continue
        # Prune when even the fractional relaxation cannot beat best.
        # Values can total ~2e13, where float rounding in the bound is
        # ~0.002; the 0.99 margin absorbs that while staying safe: a
        # true bound below best + 1 means no integer solution beats best.
        if bound(i, room, gained) <= best + 0.99:
            continue
        # Skip branch.
        stack.append((i + 1, room, gained))
        # Take branch, if it fits.
        wi = weights[i]
        if wi <= room:
            stack.append((i + 1, room - wi, gained + values[i]))
    return best


def solve_meet_in_middle(items, capacity):
    """Exact meet in the middle for small n."""
    half = len(items) // 2
    left_items = items[:half]
    right_items = items[half:]

    def enumerate_half(part):
        pairs = [(0, 0)]
        for wi, vi in part:
            pairs += [(w + wi, v + vi) for (w, v) in pairs if w + wi <= capacity]
        return pairs

    right_pairs = enumerate_half(right_items)
    # Keep only Pareto-optimal right pairs: sorted by weight ascending,
    # values strictly increasing.
    right_pairs.sort(key=lambda p: (p[0], -p[1]))
    pareto_w = []
    pareto_v = []
    best_v = -1
    for w, v in right_pairs:
        if v > best_v:
            pareto_w.append(w)
            pareto_v.append(v)
            best_v = v

    best = 0
    for w, v in enumerate_half(left_items):
        idx = bisect_right(pareto_w, capacity - w) - 1
        total = v + pareto_v[idx]
        if total > best:
            best = total
    return best


def solve_dp_capacity(items, capacity):
    """Classic DP over capacities; dp[c] = best value within capacity c."""
    dp = [0] * (capacity + 1)
    for wi, vi in items:
        # Descending scan so each item is used at most once.
        for c in range(capacity, wi - 1, -1):
            nv = dp[c - wi] + vi
            if nv > dp[c]:
                dp[c] = nv
    return dp[capacity]


def solve_dp_value(items, capacity, total_value):
    """DP over values; dp[v] = least weight achieving value v."""
    inf = capacity + 1
    dp = [inf] * (total_value + 1)
    dp[0] = 0
    for wi, vi in items:
        for v in range(total_value - vi, -1, -1):
            nw = dp[v] + wi
            if nw < dp[v + vi]:
                dp[v + vi] = nw
    # Largest value whose least weight fits.
    for v in range(total_value, -1, -1):
        if dp[v] <= capacity:
            return v
    return 0


def solve_case(raw_items, capacity):
    # Drop unusable items: too heavy to ever take, or worthless.
    items = [(w, v) for (w, v) in raw_items if w <= capacity and v > 0]
    if not items or capacity == 0:
        return 0
    total_weight = 0
    total_value = 0
    for w, v in items:
        total_weight += w
        total_value += v
    if total_weight <= capacity:
        return total_value

    n = len(items)
    # Effective capacity never needs to exceed the total weight.
    cap = capacity if capacity < total_weight else total_weight

    cost_capacity = n * cap
    cost_value = n * total_value
    dp_cost = cost_capacity if cost_capacity < cost_value else cost_value

    # Meet in the middle wins for small n when its enumeration is cheaper
    # than the DP tables.
    if n <= 36 and (1 << ((n + 1) // 2)) * 8 < dp_cost:
        return solve_meet_in_middle(items, capacity)

    # Branch and bound is usually far faster than DP on unstructured
    # instances; the budget caps the damage on adversarial ones. The
    # budget scales with the DP cost it is trying to beat.
    if n > 30:
        budget = dp_cost // 4
        if budget < 20000:
            budget = 20000
        elif budget > 400000:
            budget = 400000
        result = solve_branch_and_bound(items, capacity, budget)
        if result is not None:
            return result

    if cost_capacity <= cost_value:
        return solve_dp_capacity(items, cap)
    return solve_dp_value(items, capacity, total_value)


def solve(data):
    nums = list(map(int, data.split()))
    if not nums:
        return b""
    pos = 0
    t = nums[pos]
    pos += 1
    answers = []
    for _ in range(t):
        if pos + 1 >= len(nums):
            break
        n = nums[pos]
        capacity = nums[pos + 1]
        pos += 2
        items = []
        append = items.append
        for _ in range(n):
            append((nums[pos], nums[pos + 1]))
            pos += 2
        answers.append(str(solve_case(items, capacity)))
    return ("\n".join(answers) + "\n").encode()


def main():
    input_dir = "/input"
    if os.path.isdir(input_dir):
        names = os.listdir(input_dir)
        if names:
            name = names[0]
            with open(os.path.join(input_dir, name), "rb") as fh:
                data = fh.read()
            out = solve(data)
            os.makedirs("/output", exist_ok=True)
            stem = name[:-3] if name.endswith(".in") else name
            with open(os.path.join("/output", stem + ".out"), "wb") as fh:
                fh.write(out)
            return
    # Local fallback: stdin -> stdout (grading always provides /input).
    sys.stdout.buffer.write(solve(sys.stdin.buffer.read()))


if __name__ == "__main__":
    main()
