"""Classical experimental designs: full factorial, two-level fractional factorial, central composite and Box-Behnken.

    Input       one factor of an experiment, as the person gave it
    FRACTIONS   the standard fractions
    Plan        the runs of a design before they have real settings and an order

The functions at the end each give a data table. It remembers the design, as a dictionary in Table.design, so that the model
it was made for can be offered when it is evaluated or analyzed.

Two-level designs are worked out with bits. Run r of 2^q runs has basic factor i high if bit i of r is set. Any other column is
the product of some basic factors, written as the number with their bits. The product of two columns is then a ^ b.
"""

import itertools
import math
import random
import secrets
from dataclasses import dataclass

import numpy as np

from . import values as v
from .column import Column
from .commands import arguments
from .errors import StatError, choose
from .table import Table, _names

MOST_RUNS = 10_000
MOST_FACTORS = 15  # of a fraction
ORDERS = ("Standard order", "Run order")
BLOCK = "Block"
LETTERS = "ABCDEFGHJKLMNOP"  # without I, which stands for the column of ones
NUMERALS = {3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII"}
CLEAR = {3: "No main effect is mixed up with another one, but some are mixed up with interactions of two factors.",
         4: "No main effect is mixed up with an interaction of two factors, but some of these interactions are mixed up with each other.",
         5: "No main effect or interaction of two factors is mixed up with another one."}
DESIGNS = ("central_composite", "box_behnken")
AXIAL = ("rotatable", "face", "orthogonal_blocks")

# (factors, runs): what each factor after the basic ones is made from. These have minimum aberration: the best resolution, and
# the fewest words of that length. They are in Box, Hunter and Hunter (2005), Montgomery (2012) and Chen, Sun and Wu (1993),
# and those with 128 runs in the catalogue of the R package FrF2.
FRACTIONS = {k: x.split() for k, x in {
    (3, 4): "AB",
    (4, 8): "ABC", (5, 8): "AB AC", (6, 8): "AB AC BC", (7, 8): "AB AC BC ABC",
    (5, 16): "ABCD", (6, 16): "ABC BCD", (7, 16): "ABC BCD ACD", (8, 16): "BCD ACD ABC ABD", (9, 16): "ABC BCD ACD ABD ABCD",
    (10, 16): "ABC BCD ACD ABD ABCD AB", (11, 16): "ABC BCD ACD ABD ABCD AB AC", (12, 16): "ABC ABD ACD BCD ABCD AB AC AD",
    (13, 16): "ABC ABD ACD BCD ABCD AB AC AD BC", (14, 16): "ABC ABD ACD BCD ABCD AB AC AD BC BD",
    (15, 16): "ABC ABD ACD BCD ABCD AB AC AD BC BD CD",
    (6, 32): "ABCDE", (7, 32): "ABCD ABDE", (8, 32): "ABC ABD BCDE", (9, 32): "BCDE ACDE ABDE ABCE",
    (10, 32): "ABCD ABCE ABDE ACDE BCDE", (11, 32): "ABC BCD CDE ACD ADE BDE", (12, 32): "ABC ABD ACD BCD ABE ACE ADE",
    (13, 32): "ABC ABD ACD BCD ABE ACE BCE ADE", (14, 32): "ABC ABD ACD BCD ABE ACE BCE ADE BDE",
    (15, 32): "ABC ABD ACD BCD ABE ACE BCE ADE BDE CDE",
    (7, 64): "ABCDEF", (8, 64): "ABCD ABEF", (9, 64): "ABCD ACEF CDEF", (10, 64): "BCDF ACDF ABDE ABCE",
    (11, 64): "CDE ABCD ABF BDEF ADEF", (12, 64): "ABC ABD ACDE ACDF ABEF BCDEF", (13, 64): "ABC ABD ACE ADE BCF BDEF CDEF",
    (14, 64): "ABC ABD ABE BCDE ACF ADF AEF CDEF", (15, 64): "ABC ABD ABE BCDE ACF ADF AEF CDEF ABCDEF",
    (8, 128): "ABCDEFG", (9, 128): "ACDFG BCEFG", (10, 128): "ABCG BCDE ACDF", (11, 128): "ABCG BCDE ACDF ABCDEFG",
    (12, 128): "ABCDE ABCFG ABDF ACEG ADEFG", (13, 128): "ABCDE ABCFG ABDF ACEG CDF BCEG",
    (14, 128): "ABCDE ABCFG ABDF ACEG BCDF ACDEF BEFG", (15, 128): "ABCDE ABCFG ABDF ACEG BCDF ACDEF BEFG ABG"}.items()}

# The factors that change together in a Box-Behnken design, in blocks. Box and Behnken (1960).
BOX_BEHNKEN = {
    3: [["AB", "AC", "BC"]], 4: [["AB", "CD"], ["AC", "BD"], ["AD", "BC"]],
    5: [["AB", "BC", "CD", "DE", "AE"], ["AC", "BD", "CE", "AD", "BE"]],
    6: [["ABD", "BCE", "CDF", "ADE", "BEF", "ACF"]], 7: [["DEF", "AFG", "BEG", "ABD", "CDG", "ACE", "BCF"]]}


# ---------------------------------------------------------------- what the person gives

@dataclass(frozen=True)
class Input:
    """A factor: its name, and its settings in the order given. They are numbers, or the names of groups."""

    name: str
    settings: tuple
    continuous: bool

    @property
    def low(self):
        return min(self.settings)

    @property
    def high(self):
        return max(self.settings)

    def real(self, coded):
        """The real settings for settings from -1 (low) to 1 (high). Axial points are rounded to what can be set."""
        middle, half = (self.low + self.high) / 2, (self.high - self.low) / 2
        places = min(300, 3 - math.floor(math.log10(half)))
        exact = {-1.0: self.low, 1.0: self.high, 0.0: float(f"{middle:.12g}")}
        return np.array([exact[x] if x in exact else round(middle + x * half, places) for x in coded.tolist()])


def read_factors(factors, two_levels=False, continuous=False):
    """Check the setting called factors, such as {"Temperature": {150, 200}, "Catalyst": {"A", "B"}}."""
    example = '{"Temperature": {150, 200}, "Catalyst": {"A", "B"}}'
    if not isinstance(factors, dict) or not factors:
        raise StatError(f"Give the factors with their settings, such as {example}.")
    out = []
    for name, settings in factors.items():
        name = Table._check_name(name, "factor")
        if name in (*ORDERS, BLOCK):
            raise StatError(f'A factor can\'t be called "{name}", because the design has a column with that name.')
        if not isinstance(settings, (list, tuple, range, np.ndarray)):
            raise StatError(f'Give the settings of "{name}" as a list, such as {example}.')
        settings = [x.item() if isinstance(x, np.generic) else x for x in settings]
        numbers = [isinstance(x, (int, float)) and not isinstance(x, bool) for x in settings]
        if not all(numbers) and not all(isinstance(x, str) and x.strip() for x in settings):
            raise StatError(f'The settings of "{name}" must be all numbers, for a continuous factor, or all text, for groups.')
        if all(numbers):
            settings = [float(x) for x in settings]
            if not all(map(math.isfinite, settings)):
                raise StatError(f'The settings of "{name}" must be ordinary numbers.')
        else:
            settings = [x.strip() for x in settings]
        if len(settings) < 2:
            raise StatError(f'"{name}" needs at least two settings.')
        if len(set(settings)) < len(settings):
            raise StatError(f'"{name}" has the same setting twice.')
        if two_levels and len(settings) != 2:
            raise StatError(f'"{name}" has {len(settings)} settings, and this design needs two for each factor'
                            + (": the low and the high." if all(numbers) else "."))
        if continuous and not all(numbers):
            raise StatError(f'"{name}" holds groups, and a response surface design needs continuous factors. Use a full factorial design '
                            "instead.")
        out.append(Input(name, tuple(settings), all(numbers)))
    if len({f.name for f in out}) < len(out):
        raise StatError("Two factors have the same name.")
    return out


def _count(value, what, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float, np.number)) or value != int(value) or not low <= value <= high:
        raise StatError(f"{what} must be a whole number from {low:,} to {high:,}.")
    return int(value)


# ---------------------------------------------------------------- two-level designs

def _bits(word):
    return sum(1 << LETTERS.index(c) for c in word)


def signs(mask, count):
    """The column of -1 and 1 that is the product of the basic factors in mask, for runs 0 to count - 1."""
    out = np.ones(count)
    for i in range(mask.bit_length()):
        if mask >> i & 1:
            out *= np.where(np.arange(count) >> i & 1, 1.0, -1.0)
    return out


def word_lengths(columns):
    """How many products of 3, 4, 5... factors are always the same, for factors with these columns."""
    counts = _products(columns, max(columns).bit_length())
    return [int(counts[size][0]) for size in range(3, len(columns) + 1)]


def _products(columns, q):
    """counts[size][c] is how many products of this many factors give column c."""
    counts = np.zeros((len(columns) + 1, 1 << q), np.int64)
    counts[0][0] = 1
    places = np.arange(1 << q)
    for c in columns:
        counts[1:] += counts[:-1][:, places ^ c].copy()
    return counts


def _shortest(column, columns):
    """The smallest group of factors whose product is this column, as positions."""
    for size in range(1, len(columns) + 1):
        for some in itertools.combinations(range(len(columns)), size):
            total = 0
            for i in some:
                total ^= columns[i]
            if total == column:
                return some


def choose_blocks(columns, q, parts):
    """The columns that split 2^q runs into parts (a power of 2), or None if that would mix up a main effect with the blocks.

    Returns every column that is mixed up with the blocks. As few interactions of two factors as possible are among them, then
    as few of three, and so on. Fractions can have many, so only the best few hundred choices are followed at each step.
    """
    counts = _products(columns, q)
    size = int(counts.max()).bit_length() + q + 1  # bits for each length, so that no sum spills over into the next one
    costs = [sum(int(n) << size * (len(columns) - i) for i, n in enumerate(row)) for row in counts.T]
    main = set(columns)
    best = {frozenset(): 0}
    for _ in range(parts.bit_length() - 1):
        found = {}
        for chosen, cost in best.items():
            for c in range(1, 1 << q):
                if c in chosen:
                    continue
                more = {c, *(c ^ x for x in chosen)}
                if not more & main:
                    found[chosen | more] = cost + sum(costs[x] for x in more)
        best = dict(sorted(found.items(), key=lambda x: (x[1], sorted(x[0])))[:200])
    return sorted(next(iter(best))) if best else None


def _numbered(mixed, count):
    """The number of the block of each run, from the columns that are mixed up with the blocks."""
    basis, span = [], {0}
    for c in mixed:
        if c not in span:
            basis.append(c)
            span |= {c ^ x for x in span}
    return sum((signs(c, count) > 0).astype(int) << i for i, c in enumerate(basis)) if basis else np.zeros(count, int)


# ---------------------------------------------------------------- the runs of a design

@dataclass
class Plan:
    """The runs before they are put in order.

    runs holds a row for each run and a column for each factor: from -1 to 1 for continuous ones, and for groups the position of
    the setting. block holds the number of each run's block, from 0.
    """

    runs: np.ndarray
    block: np.ndarray
    blocks: int
    mixed: tuple = ()  # the effects mixed up with the blocks, as positions of factors


def _plan(base, blocks, replicates, mixed_for=None, whole=None):
    """Repeat the runs and put them in blocks.

    mixed_for gives the split of one replicate into some number of parts, as (block of each run, effects), or None if there is
    no good one. whole says which numbers of blocks could be used instead.
    """
    n = len(base)
    repeat = np.repeat(np.arange(replicates), n)
    if replicates % blocks == 0:
        return Plan(np.tile(base, (replicates, 1)), repeat * blocks // replicates, blocks)
    parts = blocks // replicates
    split = mixed_for(parts) if mixed_for and blocks % replicates == 0 and parts & (parts - 1) == 0 and parts < n else None
    if split is None:
        fits = [b for b in range(1, 129) if replicates % b == 0 or mixed_for and b % replicates == 0 and (b // replicates).bit_count() == 1
                and b // replicates < n and mixed_for(b // replicates) is not None]
        raise StatError(f"This design can't be put in {blocks} blocks without mixing up a factor with them. The number of blocks can be "
                        f"{_either(fits)}." + ("" if len(fits) > 1 else " More replicates allow more blocks."))
    number, mixed = split
    return Plan(np.tile(base, (replicates, 1)), repeat * parts + np.tile(number, replicates), blocks, mixed)


def _either(numbers):
    return str(numbers[0]) if len(numbers) == 1 else f"{', '.join(map(str, numbers[:-1]))} or {numbers[-1]}"


def _splitter(columns, q):
    """What _plan needs to split one replicate of a two-level design."""
    def split(parts):
        mixed = choose_blocks(columns, q, parts)
        return None if mixed is None else (_numbered(mixed, 1 << q), tuple(_shortest(c, columns) for c in mixed))
    return split


def _two_level(columns, q):
    return np.column_stack([signs(c, 1 << q) for c in columns])


def _with_centers(plan, count, factors):
    """Add center points to every block. Groups have no center, so each combination of them gets its own."""
    if not count:
        return plan
    if not any(f.continuous for f in factors):
        raise StatError("Center points need at least one continuous factor, because groups have no center.")
    some = np.array(list(itertools.product(*([0.0] if f.continuous else range(len(f.settings)) for f in factors))), float)
    some = np.tile(some, (count * plan.blocks, 1))
    block = np.repeat(np.arange(plan.blocks), len(some) // plan.blocks)
    return Plan(np.vstack([plan.runs, some]), np.concatenate([plan.block, block]), plan.blocks, plan.mixed)


# ---------------------------------------------------------------- the table

def _units(units, factors):
    units = {} if units is None else units
    if not isinstance(units, dict) or not all(isinstance(x, str) for x in units.values()):
        raise StatError('units needs the name of a factor and its units, such as {"Temperature": "°C"}.')
    for name in units:
        if name not in [f.name for f in factors]:
            raise StatError(f'units has "{name}", which is not one of the factors.')
    return units


def _responses(responses, factors):
    names = [Table._check_name(x, "response") for x in _names(responses, "responses")]
    for x in names:
        if names.count(x) > 1 or x in (*ORDERS, BLOCK) or x in [f.name for f in factors]:
            raise StatError(f'A response can\'t be called "{x}", because the design already has a column with that name.')
    return names


def _make(command, given, usual, factors, plan, about, interactions, squares):
    """The data table of a design. about holds what is particular to this type of design."""
    s = {**usual, **given}
    units, responses = _units(s["units"], factors), _responses(s["responses"], factors)
    if not isinstance(s["random_order"], bool):
        raise StatError("random_order must be true or false.")
    runs = len(plan.runs)
    standard = np.argsort(plan.block, kind="stable")  # block by block, with the center points last in each
    order = np.arange(runs)
    if s["random_order"]:
        s["seed"] = secrets.randbelow(1_000_000) if s["seed"] is None else _count(s["seed"], "The seed", 0, 2 ** 31)
        # random() gives the same numbers in every version of Python, which shuffle() does not promise
        number = random.Random(s["seed"])
        shuffled = np.array([number.random() for _ in range(runs)])
        order = np.lexsort([shuffled, plan.block[standard]])
    rows = standard[order]
    columns = [Column(ORDERS[0], "number", order + 1.0, decimals=0, description="The order of the runs before it was made random"),
               Column(ORDERS[1], "number", np.arange(runs) + 1.0, decimals=0, description="The order to do the runs in")]
    if plan.blocks > 1:
        columns.append(Column(BLOCK, "number", plan.block[rows] + 1.0, "nominal", decimals=0,
                              description="Runs done under the same conditions, such as on the same day"))
    remembered = {}
    for f, coded in zip(factors, plan.runs.T):
        if f.continuous:
            columns.append(Column(f.name, "number", f.real(coded[rows]), units=units.get(f.name, "")))
            remembered[f.name] = {"low": f.low, "high": f.high}
        else:
            columns.append(Column(f.name, "text", v.to_array([f.settings[int(i)] for i in coded[rows]], "text"),
                                  units=units.get(f.name, ""), order=f.settings))
            remembered[f.name] = {"levels": list(f.settings)}
    columns += [Column(x, "number", np.full(runs, np.nan)) for x in responses]
    names = [f.name for f in factors]
    table = Table(s["name"], columns)
    table._set(design={
        **about, "factors": remembered, "block": BLOCK if plan.blocks > 1 else None, "responses": responses,
        "interactions": interactions, "squares": squares, "runs": runs, "replicates": s["replicates"], "blocks": plan.blocks,
        "center_points": s["center_points"], "mixed_with_blocks": [[names[i] for i in x] for x in plan.mixed]})
    changed = {k: s[k] for k in given if k not in usual or s[k] != usual[k]}
    table.origin = f"{command}({arguments(changed, 'factors')})"
    return table


def _pairs_not_in(names, mixed):
    """The interactions of two factors that a model can have: all of them, but not those mixed up with the blocks."""
    lost = {frozenset(x) for x in mixed if len(x) == 2}
    pairs = [[a, b] for i, a in enumerate(names) for b in names[i + 1:]]
    return "all" if not lost and pairs else [p for p in pairs if frozenset(names.index(x) for x in p) not in lost]


def _check_size(runs):
    if runs > MOST_RUNS:
        raise StatError(f"This design has {runs:,} runs, and up to {MOST_RUNS:,} can be made. Use fewer factors or settings, or a "
                        "fraction.")


def _sizes(replicates, center_points, blocks):
    return _count(replicates, "replicates", 1, 100), _count(center_points, "center_points", 0, 100), _count(blocks, "blocks", 1, 128)


USUAL = {"responses": "Response", "replicates": 1, "center_points": 0, "blocks": 1, "units": None, "random_order": True, "seed": None}


def full_factorial_design(factors, responses="Response", replicates=1, center_points=0, blocks=1, units=None, random_order=True,
                          seed=None, name="Full factorial"):
    """Make a full factorial design: a table with every combination of the settings of the factors.

    The table has a row for each run, in the order to do them, and an empty column for each response. It remembers the design, so
    evaluate_design can show what it can tell apart.

    factors: The factors and their settings, such as {"Temperature": {150, 175, 200}, "Catalyst": {"A", "B"}}. Numbers make a
        continuous factor, and text makes groups.
    responses: The name of the column for the results, or a list of names.
    replicates: How many times every combination is run.
    center_points: How many runs to add, in each block, with every continuous factor halfway between its lowest and highest
        setting. If there are groups, each combination of them gets this many.
    blocks: How many blocks to divide the runs into. A block holds runs done under the same conditions.
    units: The units of the factors, such as {"Temperature": "°C"}.
    random_order: Whether the order of the runs is random, within each block.
    seed: A whole number that settles the random order. The same number gives the same order. Left out, one is chosen and written
        in the script.
    name: What to call the table.
    """
    given = dict(locals())
    inputs = read_factors(factors)
    replicates, center_points, blocks = _sizes(replicates, center_points, blocks)
    _check_size(math.prod(len(f.settings) for f in inputs) * replicates + center_points * blocks)
    grid = np.array([x[::-1] for x in itertools.product(*(range(len(f.settings)) for f in reversed(inputs)))], float)
    for i, f in enumerate(inputs):
        if f.continuous:
            places = np.array(f.settings)
            coded = (places - (f.low + f.high) / 2) / ((f.high - f.low) / 2)
            coded[places == f.low], coded[places == f.high] = -1, 1  # exactly
            grid[:, i] = coded[grid[:, i].astype(int)]
    split = None
    if all(len(f.settings) == 2 for f in inputs) and len(inputs) <= 7:
        split = _splitter([1 << i for i in range(len(inputs))], len(inputs))
    plan = _with_centers(_plan(grid, blocks, replicates, split), center_points, inputs)
    _check_size(len(plan.runs))
    names = [f.name for f in inputs]
    return _make("full_factorial_design", given, {**USUAL, "name": "Full factorial"}, inputs, plan, {"type": "Full factorial"},
                 _pairs_not_in(names, plan.mixed), [f.name for f in inputs if f.continuous and len(f.settings) > 2])


def _fraction(count, runs):
    """The columns of a two-level fraction, or of the full factorial, for this many factors."""
    q = runs.bit_length() - 1
    return [1 << i for i in range(min(q, count))] + ([_bits(w) for w in FRACTIONS[count, runs]] if count > q else [])


def _resolution(columns):
    return next((i for i, n in enumerate(word_lengths(columns), 3) if n), None)


def _factor_count(factors):
    """How many factors there are, from a number, a list of names, or the factors with their settings."""
    count = len(factors) if isinstance(factors, (dict, list, tuple)) else factors
    return _count(count, "The number of factors", 3, MOST_FACTORS)


def fractional_factorial_sizes(factors):
    """List the numbers of runs that a two-level fractional factorial design can have, with the resolution of each.

    Resolution III: main effects are mixed up with interactions of two factors. IV: main effects are clear of them, but these
    interactions are mixed up with each other. V or more: main effects and these interactions are all clear of each other.

    factors: How many factors, a list of their names, or the factors with their settings.
    """
    count = _factor_count(factors)
    names = list(factors) if isinstance(factors, (dict, list, tuple)) else list(LETTERS[:count])
    rows = []
    for runs in sorted(r for k, r in FRACTIONS if k == count):
        q = runs.bit_length() - 1
        rows.append((runs, f"1/{2 ** (count - q)}", NUMERALS[_resolution(_fraction(count, runs))],
                     ", ".join(f"{names[q + i]} = {' × '.join(names[LETTERS.index(c)] for c in w)}"
                               for i, w in enumerate(FRACTIONS[count, runs]))))
    kinds = ("number", "text", "text", "text")
    table = Table("Fractional factorial sizes", [Column(n, t, v.to_array(x, t)) for n, t, x in
                                                 zip(("runs", "fraction", "resolution", "generators"), kinds, zip(*rows))])
    table.origin = f"fractional_factorial_sizes({arguments({'factors': factors}, 'factors')})"
    return table


def fractional_factorial_design(factors, runs, responses="Response", replicates=1, center_points=0, blocks=1, units=None,
                                random_order=True, seed=None, name="Fractional factorial"):
    """Make a two-level fractional factorial design: a part of the full factorial, chosen to lose as little as possible.

    Some effects can't be told apart in a fraction. fractional_factorial_sizes lists the choices, and evaluate_design shows which
    effects are mixed up. The standard fraction for the size is used, which has minimum aberration.

    factors: The 3 to 15 factors, each with two settings, such as {"Temperature": {150, 200}, "Catalyst": {"A", "B"}}. Numbers
        make a continuous factor, and text makes groups.
    runs: The number of runs before replicates and center points: 4, 8, 16, 32, 64 or 128.
    responses: The name of the column for the results, or a list of names.
    replicates: How many times the fraction is run.
    center_points: How many runs to add, in each block, with every continuous factor halfway between its low and high. If there
        are groups, each combination of them gets this many.
    blocks: How many blocks to divide the runs into. A block holds runs done under the same conditions.
    units: The units of the factors, such as {"Temperature": "°C"}.
    random_order: Whether the order of the runs is random, within each block.
    seed: A whole number that settles the random order. The same number gives the same order. Left out, one is chosen and written
        in the script.
    name: What to call the table.
    """
    given = dict(locals())
    inputs = read_factors(factors, two_levels=True)
    count = _factor_count(factors)
    replicates, center_points, blocks = _sizes(replicates, center_points, blocks)
    sizes = sorted(r for k, r in FRACTIONS if k == count)
    if runs not in sizes:
        full = f" The full factorial has {2 ** count:,} runs." if count <= 7 else ""
        raise StatError(f"A fraction with {count} factors can have {_either(sizes)} runs.{full}")
    runs = int(runs)
    q, columns, names = runs.bit_length() - 1, _fraction(count, runs), [f.name for f in inputs]
    base = _two_level(columns, q)
    for i, f in enumerate(inputs):
        if not f.continuous:
            base[:, i] = base[:, i] > 0
    plan = _with_centers(_plan(base, blocks, replicates, _splitter(columns, q)), center_points, inputs)
    _check_size(len(plan.runs))
    resolution = _resolution(columns)
    about = {"type": "Fractional factorial", "fraction": f"1/{2 ** (count - q)}", "resolution": resolution,
             "generators": [[names[q + i], [names[LETTERS.index(c)] for c in w]] for i, w in enumerate(FRACTIONS[count, runs])]}
    return _make("fractional_factorial_design", given, {**USUAL, "name": "Fractional factorial"}, inputs, plan, about,
                 _pairs_not_in(names, plan.mixed) if resolution > 4 else [], [])


def _composite(count, axial, blocks, replicates, center_points):
    """The runs of a central composite design, and the distance of its axial points."""
    cube = min([r for k, r in FRACTIONS if k == count and _resolution(_fraction(k, r)) > 4], default=1 << count)
    q, columns = cube.bit_length() - 1, _fraction(count, cube)
    parts = max(blocks - 1, 1)

    def split(n):
        """The cube in n blocks. No interaction of two factors may be mixed up with them, as the model has them all."""
        found = (np.zeros(cube, int), ()) if n == 1 else _splitter(columns, q)(n) if n.bit_count() == 1 and n < cube else None
        return None if found is None or any(len(x) < 3 for x in found[1]) else found
    if split(parts) is None:
        raise StatError(f"A central composite design with {count} factors can have "
                        f"{_either([1, *(n + 1 for n in (1, 2, 4, 8, 16) if split(n))])} blocks.")
    number, mixed = split(parts)
    distance = {"rotatable": cube ** 0.25, "face": 1.0}.get(axial, axial)
    if axial == "orthogonal_blocks":
        if blocks == 1:
            raise StatError('axial: "orthogonal_blocks" needs at least 2 blocks.')
        distance = math.sqrt(count * (1 + center_points / (2 * count * replicates)) / (1 + center_points * parts / (cube * replicates)))
    star = np.zeros((2 * count, count))
    star[np.arange(2 * count), np.arange(2 * count) // 2] = np.tile([-distance, distance], count)
    base = np.vstack([_two_level(columns, q), star])
    block = np.concatenate([number, np.full(2 * count, blocks - 1)])
    return Plan(np.tile(base, (replicates, 1)), np.tile(block, replicates), blocks, mixed), distance, cube


def _box_behnken(count, blocks, replicates):
    if count not in BOX_BEHNKEN:
        raise StatError(f"A Box-Behnken design can have 3 to 7 factors, and this has {count}.")
    groups, runs, number, mixed = BOX_BEHNKEN[count], [], [], ()
    halves = count > 5 and blocks == 2  # each group of three factors is split by their product
    if blocks not in {1, len(groups), 2 if count > 5 else 1}:
        fits = sorted({1, len(groups), 2 if count > 5 else 1})
        raise StatError(f"A Box-Behnken design with {count} factors can have {_either(fits)} block{'s' if len(fits) > 1 else ''}.")
    for block, words in enumerate(groups):
        for word in words:
            part = np.zeros((1 << len(word), count))
            for i, c in enumerate(word):
                part[:, LETTERS.index(c)] = signs(1 << i, len(part))
            runs.append(part)
            number.append((signs(7, len(part)) > 0).astype(int) if halves else np.full(len(part), block if blocks > 1 else 0))
    return Plan(np.tile(np.vstack(runs), (replicates, 1)), np.tile(np.concatenate(number), replicates), blocks, mixed)


def response_surface_design(factors, design="central_composite", axial="rotatable", responses="Response", replicates=1,
                            center_points=4, blocks=1, units=None, random_order=True, seed=None, name="Response surface"):
    """Make a response surface design, to find how a response bends as continuous factors change, and where it is best.

    The design can estimate all main effects, interactions of two factors and squares.

    factors: The low and high setting of each factor, such as {"Temperature": {150, 200}, "Time": {10, 30}}. A central composite
        design can have 2 to 8 factors, and a Box-Behnken design 3 to 7.
    design: "central_composite" is a two-level factorial, or a fraction of it for 5 factors or more, with two axial points for each
        factor. "box_behnken" has each factor at its low, middle and high, and never has all of them at an extreme together.
    axial: Where the axial points of a central composite design are. "rotatable" puts them outside the low and high, so that
        predictions are equally precise in every direction. "face" puts them at the low and high, so that no setting goes
        further. "orthogonal_blocks" puts them where the blocks don't affect the estimates. A number is their distance from the
        center, where the low and high are at 1.
    responses: The name of the column for the results, or a list of names.
    replicates: How many times every run except the center points is done.
    center_points: How many runs, in each block, have every factor halfway between its low and high.
    blocks: How many blocks to divide the runs into. A block holds runs done under the same conditions.
    units: The units of the factors, such as {"Temperature": "°C"}.
    random_order: Whether the order of the runs is random, within each block.
    seed: A whole number that settles the random order. The same number gives the same order. Left out, one is chosen and written
        in the script.
    name: What to call the table.
    """
    given = dict(locals())
    choose(design, DESIGNS, "response surface design")
    inputs = read_factors(factors, two_levels=True, continuous=True)
    replicates, center_points, blocks = _sizes(replicates, center_points, blocks)
    if isinstance(axial, str):
        choose(axial, AXIAL, "place for the axial points")
    elif isinstance(axial, bool) or not isinstance(axial, (int, float)) or not 0 < axial <= 100:
        raise StatError("axial must be a distance above 0, or one of: " + ", ".join(f'"{x}"' for x in AXIAL) + ".")
    if design == "box_behnken":
        if axial != "rotatable":
            raise StatError("A Box-Behnken design has no axial points, so leave out axial.")
        plan, about = _box_behnken(len(inputs), blocks, replicates), {"type": "Box-Behnken"}
    else:
        if not 2 <= len(inputs) <= 8:
            raise StatError(f"A central composite design can have 2 to 8 factors, and this has {len(inputs)}.")
        plan, distance, cube = _composite(len(inputs), axial, blocks, replicates, center_points)
        about = {"type": "Central composite", "axial_distance": distance, "cube_runs": cube}
    usual = {**USUAL, "center_points": 4, "design": "central_composite", "axial": "rotatable", "name": "Response surface"}
    return _make("response_surface_design", given, usual, inputs, _with_centers(plan, center_points, inputs), about, "all", "all")


DESIGN_FUNCTIONS = (full_factorial_design, fractional_factorial_design, response_surface_design)
