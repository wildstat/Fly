"""Classical designs, compared with published tables and with the R packages FrF2 and rsm."""

import itertools
import math
from collections import Counter

import numpy as np
import pytest

import fly
from fly import designs, language
from fly.errors import StatError

LETTERS = designs.LETTERS

# How many words of 3, 4, 5, 6 and 7 letters the defining relation of each standard fraction has: the word length patterns of the
# catalogue of Chen, Sun and Wu (1993), and for 128 runs those of the catalogue in FrF2.
WORDS = {(3, 4): [1], (4, 8): [0, 1], (5, 8): [2, 1, 0], (6, 8): [4, 3, 0, 0], (7, 8): [7, 7, 0, 0, 1], (5, 16): [0, 0, 1], (6, 16): [0, 3, 0, 0], (7, 16): [0, 7,
         0, 0, 0], (8, 16): [0, 14, 0, 0, 0], (9, 16): [4, 14, 8, 0, 4], (10, 16): [8, 18, 16, 8, 8], (11, 16): [12, 26, 28, 24, 20], (12, 16): [16,
         39, 48, 48, 48], (13, 16): [22, 55, 72, 96, 116], (14, 16): [28, 77, 112, 168, 232], (15, 16): [35, 105, 168, 280, 435], (6, 32): [0, 0, 0,
         1], (7, 32): [0, 1, 2, 0, 0], (8, 32): [0, 3, 4, 0, 0], (9, 32): [0, 6, 8, 0, 0], (10, 32): [0, 10, 16, 0, 0], (11, 32): [0, 25, 0, 27, 0],
         (12, 32): [0, 38, 0, 52, 0], (13, 32): [0, 55, 0, 96, 0], (14, 32): [0, 77, 0, 168, 0], (15, 32): [0, 105, 0, 280, 0], (7, 64): [0, 0, 0, 0,
         1], (8, 64): [0, 0, 2, 1, 0], (9, 64): [0, 1, 4, 2, 0], (10, 64): [0, 2, 8, 4, 0], (11, 64): [0, 4, 14, 8, 0], (12, 64): [0, 6, 24, 16, 0],
         (13, 64): [0, 14, 28, 24, 24], (14, 64): [0, 22, 40, 36, 56], (15, 64): [0, 30, 60, 60, 105], (8, 128): [0, 0, 0, 0], (9, 128): [0, 0, 0, 3],
         (10, 128): [0, 0, 3, 3], (11, 128): [0, 0, 6, 6], (12, 128): [0, 1, 8, 12], (13, 128): [0, 2, 16, 18], (14, 128): [0, 3, 24, 36], (15, 128):
         [0, 7, 32, 52]}


def two(names, **more):
    return {**{n: [-1, 1] for n in names}, **more}


def coded(table, names=None):
    """The runs as a matrix, with groups numbered from 0."""
    out = []
    for n in names or table.design["factors"]:
        c = table.column(n)
        out.append(c.data.astype(float) if c.type == "number" else c.codes()[1].astype(float))
    return np.column_stack(out)


def same_runs(a, b):
    return Counter(map(tuple, np.round(a, 6) + 0.0)) == Counter(map(tuple, np.round(b, 6) + 0.0))


# ---------------------------------------------------------------- full factorial

def test_full_factorial_has_every_combination_once():
    t = fly.full_factorial_design({"T": [150, 175, 200], "Catalyst": ["B", "A"], "P": [1, 2]}, seed=1)
    runs = list(zip(*(t.column_values(n) for n in ("T", "Catalyst", "P"))))
    assert sorted(runs) == sorted(itertools.product([150, 175, 200], ["B", "A"], [1, 2]))
    assert t.column_names == ["Standard order", "Run order", "T", "Catalyst", "P", "Response"]
    assert t.column_values("Run order") == list(range(1, 13)) and sorted(t.column_values("Standard order")) == list(range(1, 13))
    assert t.column_values("Response") == [None] * 12 and t.column_settings("Response")["measure"] == "continuous"
    assert t.column_settings("Catalyst")["order"] == ["B", "A"]  # the order the person gave


def test_standard_order_is_the_published_one():
    """The first factor changes fastest, as in the tables of Box, Hunter and Hunter."""
    t = fly.full_factorial_design(two("ABC"), random_order=False)
    assert coded(t).tolist() == [[-1, -1, -1], [1, -1, -1], [-1, 1, -1], [1, 1, -1], [-1, -1, 1], [1, -1, 1], [-1, 1, 1], [1, 1, 1]]
    assert t.column_values("Standard order") == t.column_values("Run order")


def test_replicates_and_center_points():
    t = fly.full_factorial_design({"T": [150, 200], "P": [1, 3]}, replicates=2, center_points=3, seed=2)
    runs = Counter(zip(t.column_values("T"), t.column_values("P")))
    assert runs == {(150, 1): 2, (150, 3): 2, (200, 1): 2, (200, 3): 2, (175, 2): 3}
    t = fly.full_factorial_design({"T": [150, 200], "C": ["a", "b"]}, center_points=2, seed=2)
    assert Counter(zip(t.column_values("T"), t.column_values("C")))[175, "a"] == 2 and t.row_count == 8
    with pytest.raises(StatError, match="groups have no center"):
        fly.full_factorial_design({"C": ["a", "b"]}, center_points=1)


# Montgomery (2012), table 7.9: how many interactions of 2, 3, 4... factors are mixed up with the blocks
@pytest.mark.parametrize("factors, blocks, lengths", [
    (3, 2, {3: 1}), (3, 4, {2: 3}), (4, 2, {4: 1}), (4, 4, {2: 1, 3: 2}), (4, 8, {2: 6, 4: 1}), (5, 2, {5: 1}), (5, 4, {3: 2, 4: 1}),
    (5, 8, {2: 2, 3: 4, 4: 1}), (6, 2, {6: 1}), (6, 4, {4: 3}), (6, 8, {3: 4, 4: 3}), (7, 2, {7: 1}), (7, 4, {4: 1, 5: 2}), (7, 8, {3: 3, 4: 2, 5: 1, 6: 1}),
])
def test_blocks_of_a_full_factorial(factors, blocks, lengths):
    t = fly.full_factorial_design(two(LETTERS[:factors]), blocks=blocks, seed=1)
    mixed = t.design["mixed_with_blocks"]
    found = Counter(map(len, mixed))
    # at least as good as the published choice: no more of the shortest, then of the next
    assert [found[i] for i in range(2, 8)] <= [lengths.get(i, 0) for i in range(2, 8)]
    assert len(mixed) == blocks - 1
    block, x = np.array(t.column_values("Block")), coded(t)
    assert set(Counter(block).values()) == {2 ** factors // blocks}
    for effect in mixed:
        product = np.prod([x[:, LETTERS.index(n)] for n in effect], axis=0)
        assert all(len(set(product[block == b])) == 1 for b in set(block))
    assert all(x[block == b].sum(axis=0).tolist() == [0] * factors for b in set(block))  # the main effects are clear


def test_blocks_hold_replicates_when_they_can():
    t = fly.full_factorial_design({"A": [1, 2, 3], "B": [1, 2]}, replicates=4, blocks=2, seed=1)
    runs = Counter(zip(t.column_values("Block"), t.column_values("A"), t.column_values("B")))
    assert set(runs.values()) == {2} and len(runs) == 12 and t.design["mixed_with_blocks"] == []
    t = fly.full_factorial_design(two("ABC"), replicates=2, blocks=4, seed=1)
    assert t.design["mixed_with_blocks"] == [["A", "B", "C"]]
    with pytest.raises(StatError, match="can be 1 or 3"):
        fly.full_factorial_design({"A": [1, 2, 3], "B": [1, 2]}, replicates=3, blocks=2)
    with pytest.raises(StatError, match="1, 2 or 4"):
        fly.full_factorial_design(two("ABC"), blocks=8)


def test_the_run_order_is_random_within_blocks_and_can_be_repeated():
    def make(seed):
        return fly.full_factorial_design(two("ABCD"), blocks=2, seed=seed)
    a, b, c = make(5), make(5), make(6)
    assert coded(a).tolist() == coded(b).tolist() != coded(c).tolist()
    assert a.column_values("Block") == [1] * 8 + [2] * 8
    # these must never change, or old scripts would give other designs
    assert a.column_values("Standard order") == [7, 8, 1, 5, 2, 3, 6, 4, 12, 14, 13, 15, 16, 10, 11, 9]
    t = fly.full_factorial_design(two("AB"))  # the seed it chose is in the script
    again = language.Interpreter()
    again.run("t = " + t.origin)
    assert coded(again.variables["t"]).tolist() == coded(t).tolist()


# ---------------------------------------------------------------- fractions

@pytest.mark.parametrize("count, runs", list(designs.FRACTIONS))
def test_fractions_are_the_published_ones(count, runs):
    columns = designs._fraction(count, runs)
    assert designs.word_lengths(columns)[:len(WORDS[count, runs])] == WORDS[count, runs]
    x = designs._two_level(columns, runs.bit_length() - 1)
    assert len(np.unique(x, axis=0)) == runs
    assert (x.T @ x == runs * np.eye(count)).all()  # main effects are clear of each other


def test_generators_of_well_known_fractions():
    """As in Box, Hunter and Hunter (2005) and Montgomery (2012)."""
    t = fly.fractional_factorial_design(two("ABCDEFG"), 8, seed=1)
    x = {n: np.array(t.column_values(n)) for n in "ABCDEFG"}
    for n, made in {"D": "AB", "E": "AC", "F": "BC", "G": "ABC"}.items():
        assert (x[n] == np.prod([x[m] for m in made], axis=0)).all()
    assert t.design["resolution"] == 3 and t.design["interactions"] == [] and t.design["fraction"] == "1/16"
    t = fly.fractional_factorial_design(two("ABCDE"), 16, seed=1)
    assert t.design["generators"] == [["E", ["A", "B", "C", "D"]]] and t.design["resolution"] == 5 and t.design["interactions"] == "all"


def test_fractional_factorial_sizes():
    """The resolutions of table 8.14 of Montgomery (2012)."""
    known = {3: {4: "III"}, 4: {8: "IV"}, 5: {8: "III", 16: "V"}, 6: {8: "III", 16: "IV", 32: "VI"}, 7: {8: "III", 16: "IV", 32: "IV", 64: "VII"},
             8: {16: "IV", 32: "IV", 64: "V", 128: "VIII"}, 9: {16: "III", 32: "IV", 64: "IV", 128: "VI"},
             10: {16: "III", 32: "IV", 64: "IV", 128: "V"}, 11: {16: "III", 32: "IV", 64: "IV", 128: "V"}, 15: {16: "III", 32: "IV", 64: "IV", 128: "IV"}}
    for count, sizes in known.items():
        t = fly.fractional_factorial_sizes(count)
        assert dict(zip(t.column_values("runs"), t.column_values("resolution"))) == sizes
    t = fly.fractional_factorial_sizes(["Heat", "Time", "Speed"])
    assert t.column_values("generators") == ["Speed = Heat × Time"] and t.column_values("fraction") == ["1/2"]


def test_blocks_of_a_fraction_keep_main_effects_clear():
    for count, runs, blocks in ((6, 16, 2), (7, 16, 2), (8, 32, 4), (9, 64, 8), (15, 128, 4)):
        t = fly.fractional_factorial_design(two(LETTERS[:count]), runs, blocks=blocks, seed=1)
        block, x = np.array(t.column_values("Block")), coded(t)
        assert all((x[block == b].sum(axis=0) == 0).all() for b in set(block))
    with pytest.raises(StatError, match="in 2 blocks without mixing up a factor.* can be 1. More replicates"):
        fly.fractional_factorial_design(two("ABCDEFG"), 8, blocks=2)


def test_groups_in_a_fraction():
    t = fly.fractional_factorial_design(two("ABC", D=["old", "new"]), 8, seed=1)
    d = np.where(np.array(t.column_values("D")) == "new", 1, -1)
    assert (d == np.prod(coded(t, "ABC"), axis=1)).all()


# ---------------------------------------------------------------- response surfaces

@pytest.mark.parametrize("count, cube, alpha", [(2, 4, 1.414), (3, 8, 1.682), (4, 16, 2.0), (5, 16, 2.0), (6, 32, 2.378), (7, 64, 2.828), (8, 64, 2.828)])
def test_rotatable_central_composite(count, cube, alpha):
    """The cube and the axial distance of table 7.6 of Myers, Montgomery and Anderson-Cook (2009)."""
    t = fly.response_surface_design(two(LETTERS[:count]), center_points=5, seed=1)
    x = coded(t)
    assert len(x) == cube + 2 * count + 5 and t.design["cube_runs"] == cube
    assert t.design["axial_distance"] == pytest.approx(alpha, abs=6e-4)
    assert (np.count_nonzero(np.round(np.abs(x), 3) == 1, axis=1) == count).sum() == cube or alpha == 1
    x = np.sign(x) * np.where(np.abs(x) > 1, t.design["axial_distance"], np.abs(x))
    assert (x ** 4).sum(axis=0) == pytest.approx(3 * (x[:, 0] ** 2 * x[:, 1] ** 2).sum())  # what makes it rotatable


def test_axial_points():
    t = fly.response_surface_design({"T": [150, 200], "P": [1, 3]}, axial="face", seed=1)
    assert set(t.column_values("T")) == {150, 175, 200} and t.design["axial_distance"] == 1
    t = fly.response_surface_design({"T": [150, 200], "P": [1, 3]}, axial=1.5, seed=1)
    assert set(t.column_values("T")) == {137.5, 150, 175, 200, 212.5}
    assert sorted(set(fly.response_surface_design({"T": [150, 200], "P": [1, 3]}, seed=1).column_values("T")))[0] == 139.64  # not 139.644660940...
    for count, alpha in ((2, 1.414214), (3, 1.825742), (4, 2.19089)):  # ccd(k, n0 = c(4, 4), alpha = "orthogonal") of rsm
        t = fly.response_surface_design(two(LETTERS[:count]), axial="orthogonal_blocks", blocks=2, seed=1)
        assert t.design["axial_distance"] == pytest.approx(alpha, abs=1e-6)
        x, block = coded(t), np.array(t.column_values("Block"))
        shares = [(x[block == b] ** 2).mean(axis=0) for b in (1, 2)]
        assert shares[0] == pytest.approx(shares[1], abs=1e-3)


def test_blocks_of_a_central_composite():
    t = fly.response_surface_design(two("ABC"), blocks=3, center_points=2, seed=1)
    assert Counter(t.column_values("Block")) == {1: 6, 2: 6, 3: 8} and t.design["mixed_with_blocks"] == [["A", "B", "C"]]
    with pytest.raises(StatError, match="can have 1 or 2 blocks"):
        fly.response_surface_design(two("AB"), blocks=3)


@pytest.mark.parametrize("count, runs, blocks", [(3, 12, (1,)), (4, 24, (1, 3)), (5, 40, (1, 2)), (6, 48, (1, 2)), (7, 56, (1, 2))])
def test_box_behnken(count, runs, blocks):
    """The sizes and blocks of Box and Behnken (1960). Blocks don't affect any estimate."""
    for b in blocks:
        t = fly.response_surface_design(two(LETTERS[:count]), design="box_behnken", blocks=b, center_points=3, seed=1)
        x = coded(t)
        assert len(x) == runs + 3 * b and set(x.ravel()) == {-1, 0, 1}
        r = t.evaluate_design()
        assert None not in r.output_table("Precision of the estimates").column_values("relative_standard_error")
        if b > 1:
            e = r.output_table("Correlations between effects")
            assert [s for a, w, s in zip(*(e.column_values(k) for k in ("effects", "with", "largest_size"))) if w == "blocks"] == pytest.approx([0] * 3, abs=1e-9)
    with pytest.raises(StatError, match=f"{count} factors can have"):
        fly.response_surface_design(two(LETTERS[:count]), design="box_behnken", blocks=7)


def test_box_behnken_of_three_factors():
    t = fly.response_surface_design(two("ABC"), design="box_behnken", center_points=1, seed=1)
    wanted = [(a, b, 0) for a in (-1, 1) for b in (-1, 1)] + [(a, 0, b) for a in (-1, 1) for b in (-1, 1)] + [(0, a, b) for a in (-1, 1) for b in (-1, 1)] + [(0, 0, 0)]
    assert same_runs(coded(t), np.array(wanted, float))


# ---------------------------------------------------------------- mistakes

@pytest.mark.parametrize("call, message", [
    (lambda: fly.full_factorial_design({}), "Give the factors with their settings"),
    (lambda: fly.full_factorial_design({"A": 5}), 'settings of "A" as a list'),
    (lambda: fly.full_factorial_design({"A": [1]}), "at least two settings"),
    (lambda: fly.full_factorial_design({"A": [1, 1]}), "same setting twice"),
    (lambda: fly.full_factorial_design({"A": [1, "b"]}), "all numbers.*or all text"),
    (lambda: fly.full_factorial_design({"A": [1, math.inf]}), "ordinary numbers"),
    (lambda: fly.full_factorial_design({"Block": [1, 2]}), "has a column with that name"),
    (lambda: fly.full_factorial_design({"A": [1, 2]}, responses=["A"]), "already has a column"),
    (lambda: fly.full_factorial_design({"A": [1, 2]}, replicates=0), "replicates must be a whole number from 1"),
    (lambda: fly.full_factorial_design({"A": [1, 2]}, seed=1.5), "The seed must be a whole number"),
    (lambda: fly.full_factorial_design({"A": [1, 2]}, random_order="no"), "true or false"),
    (lambda: fly.full_factorial_design({"A": [1, 2]}, units={"B": "mm"}), "not one of the factors"),
    (lambda: fly.full_factorial_design({f"x{i}": [1, 2] for i in range(20)}), "1,048,576 runs"),
    (lambda: fly.fractional_factorial_design(two("ABCDEF"), 10), "can have 8, 16 or 32 runs. The full factorial has 64"),
    (lambda: fly.fractional_factorial_design({"A": [1, 2, 3], "B": [1, 2], "C": [1, 2]}, 4), "needs two for each factor"),
    (lambda: fly.fractional_factorial_design(two("AB"), 4), "number of factors must be a whole number from 3 to 15"),
    (lambda: fly.response_surface_design({"A": [1, 2], "B": ["a", "b"]}), "needs continuous factors"),
    (lambda: fly.response_surface_design(two("AB"), design="box_behnken"), "3 to 7 factors"),
    (lambda: fly.response_surface_design(two("ABC"), design="box_behnken", axial="face"), "no axial points"),
    (lambda: fly.response_surface_design(two("AB"), axial="orthogonal_blocks"), "at least 2 blocks"),
    (lambda: fly.response_surface_design(two("AB"), axial="far"), "place for the axial points"),
    (lambda: fly.response_surface_design(two("AB"), axial=-1), "distance above 0"),
])
def test_mistakes_are_explained(call, message):
    with pytest.raises(StatError, match=message):
        call()


# ---------------------------------------------------------------- what the table remembers

def test_the_design_stays_with_the_table(tmp_path):
    t = fly.fractional_factorial_design({"A": [1, 2], "B": [1, 2], "C": [5, 9], "D": ["x", "y"]}, 8, responses=["Yield", "Cost"], units={"C": "mm"},
                                        blocks=2, seed=3, name="Trial")
    assert t.column_settings("C")["units"] == "mm"
    t.save(tmp_path / "t.flytable")
    assert fly.open(tmp_path / "t.flytable").design == t.design
    before = t.design
    t.rename_column("A", "Heat")
    assert t.design["generators"] == [["D", ["Heat", "B", "C"]]] and list(t.design["factors"]) == ["Heat", "B", "C", "D"]
    t.undo()
    assert t.design == before
    assert t.subset("1-4").design == before and t.subset("1-4", ["A", "B"]).design is None
    t.delete_columns("Cost")
    assert t.design["responses"] == ["Yield"]
    t.delete_columns("C")
    assert t.design is None
    t.undo()
    assert t.design is not None


def test_a_file_with_an_odd_design_still_opens(tmp_path):
    t = fly.full_factorial_design(two("AB"), seed=1)
    path = tmp_path / "t.flytable"
    t.save(path)
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('"responses":', '"other":'), encoding="utf-8")
    assert fly.open(path).design is None
    path.write_text(text.replace('"low":-1.0', '"low":"?"'), encoding="utf-8")
    assert fly.open(path).design is None and fly.open(path).row_count == 4


def test_designs_in_a_script(tmp_path):
    script = '''d = full_factorial_design({"T": {150, 200}, "C": {"a", "b"}}, responses: "Yield", replicates: 2, seed: 4, name: "Trial")
print(d.row_count)
print(fractional_factorial_sizes(5).column_values("resolution"))
s = response_surface_design({"T": {150, 200}, "P": {1, 3}}, axial: "face", units: {"T": "°C"}, random_order: false)
'''
    shown, run = [], language.Interpreter(write=lambda x: shown.append(x))
    run.run(script)
    assert shown == ["8", '{"III", "V"}']
    log = run.workspace.script
    assert log.splitlines()[0] == 'd = full_factorial_design({"T": {150, 200}, "C": {"a", "b"}}, responses: "Yield", replicates: 2, seed: 4, name: "Trial")'
    assert 's = response_surface_design({"T": {150, 200}, "P": {1, 3}}, axial: "face", units: {"T": "°C"}, random_order: false)' in log
    again = language.Interpreter()
    again.run(log)
    assert coded(again.variables["d"]).tolist() == coded(run.variables["d"]).tolist()
