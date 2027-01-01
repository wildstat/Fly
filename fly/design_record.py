"""What a table remembers about the experimental design that it was made as.

It is a dictionary, kept in Table.design and in .flytable files:

    type, runs, replicates, blocks, center_points   how it was made
    factors               for each factor its "low" and "high", or its "levels"
    block, responses      the names of these columns. block is None without blocks
    interactions, squares the model it was made for: "all", or a list of pairs and a list of names
    mixed_with_blocks     the effects that are mixed up with the blocks, as lists of names
    fraction, resolution, generators    only for a fraction
    axial_distance, cube_runs           only for a central composite design
"""


def renamed(design, old, new):
    """What a table remembers about its design, after a column got a new name."""
    def one(x):
        return new if x == old else x
    out = {**design, "factors": {one(k): x for k, x in design["factors"].items()}, "block": one(design["block"]),
           "responses": [one(x) for x in design["responses"]],
           "mixed_with_blocks": [list(map(one, x)) for x in design["mixed_with_blocks"]]}
    for k in ("interactions", "squares"):
        out[k] = design[k] if design[k] == "all" else [one(x) if isinstance(x, str) else list(map(one, x)) for x in design[k]]
    if "generators" in design:
        out["generators"] = [[one(k), list(map(one, x))] for k, x in design["generators"]]
    return out


def kept(design, names):
    """What is remembered when a table has only these columns. Without all of its factors it is no longer that design."""
    if design is None or not set(design["factors"]) <= set(names) or design["block"] and design["block"] not in names:
        return None
    return {**design, "responses": [x for x in design["responses"] if x in names]}


def check_remembered(design, names):
    """What a file says about a design, or None if it isn't something that this version of Fly can use."""
    try:
        for f in design["factors"].values():
            if "levels" not in f and not float(f["low"]) < float(f["high"]):
                return None
        design = renamed(design, None, None)
        for k in ("type", "runs", "replicates", "blocks", "center_points"):
            design[k]
        used = {x for k in ("interactions", "squares") if design[k] != "all" for p in design[k] for x in ([p] if isinstance(p, str) else p)}
        return kept(design, names) if used <= set(design["factors"]) else None
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
