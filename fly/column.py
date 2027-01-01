"""A column: one named, typed variable."""

from dataclasses import dataclass, replace

import numpy as np

from . import values as v
from .errors import StatError

MEASURES = ("continuous", "ordinal", "nominal")


@dataclass(frozen=True, eq=False)
class Column:
    """One variable. Columns never change in place; an edit makes a new one.

    type      what is stored: number, text or date
    measure   how analyses treat it: continuous, ordinal or nominal
    """

    name: str
    type: str
    data: np.ndarray
    measure: str = ""
    formula: str | None = None
    units: str = ""
    description: str = ""
    decimals: int | None = None
    order: tuple | None = None
    unclear: int = 0  # how many values the formula made missing because number could read them two ways

    def __post_init__(self):
        if not self.measure:
            object.__setattr__(self, "measure", "nominal" if self.type == "text" else "continuous")
        self.data.flags.writeable = False

    def change(self, **changes):
        return replace(self, **changes)

    def take(self, index):
        """The same column with only the rows at these positions. -1 gives a missing row."""
        index = np.asarray(index, dtype=np.int64)
        if len(self.data) == 0:
            return self.change(data=v.empty(self.type, len(index)))
        data = self.data[index]
        if (index < 0).any():
            data[index < 0] = v.empty(self.type, 1)[0]
        return self.change(data=data)

    def missing(self):
        return v.is_missing(self.data)

    def codes(self):
        """Return (levels, codes): the distinct values in order, and each row's
        position in them, with -1 for missing."""
        found, codes = {}, np.empty(len(self.data), dtype=np.int64)
        if self.type == "text":
            for i, x in enumerate(self.data):
                codes[i] = -1 if x is None else found.setdefault(x, len(found))
            levels = list(found)
            by = sorted(range(len(levels)), key=lambda i: (levels[i].lower(), levels[i]))
            rank = np.empty(len(levels) + 1, dtype=np.int64)
            rank[by] = np.arange(len(levels))
            rank[-1] = -1
            codes = rank[codes]
            levels = [levels[i] for i in by]
        else:
            missing = self.missing()
            unique, inverse = np.unique(self.data[~missing], return_inverse=True)
            codes[missing] = -1
            codes[~missing] = inverse
            levels = [v.to_python(x) for x in unique]
        if self.order:
            wanted = [v.to_python(v.to_stored(x, self.type)) for x in self.order]
            position = {x: i for i, x in enumerate(levels)}
            first = [position[x] for x in wanted if x in position]
            by = first + [i for i in range(len(levels)) if i not in set(first)]
            rank = np.empty(len(levels) + 1, dtype=np.int64)
            rank[by] = np.arange(len(levels))
            rank[-1] = -1
            codes = rank[codes]
            levels = [levels[i] for i in by]
        return levels, codes

    def convert(self, type, invalid="refuse", decimal_mark="."):
        """The same column stored as another type."""
        if type == self.type:
            return self
        out = v.empty(type, len(self.data))
        bad = []
        for i, x in enumerate(self.data):
            x = v.to_python(x)
            if x is None:
                continue
            try:
                out[i] = v.to_stored(x if isinstance(x, str) else v.show(x), type, decimal_mark)
            except StatError:
                bad.append((i + 1, v.show(x)))
        if bad and invalid == "refuse":
            row, text = bad[0]
            count = "1 value" if len(bad) == 1 else f"{len(bad)} values"
            raise StatError(f'{count} in "{self.name}" can\'t be read as a {type}, such as "{text}" in row {row}. '
                            f'Fix them first, or use invalid="missing" to make them missing.')
        order = self.order
        if order:
            order = tuple(v.show(x) for x in order) if type == "text" else None
        measure = "nominal" if type == "text" and self.measure == "continuous" else (
            "continuous" if self.type == "text" and self.measure == "nominal" else self.measure)
        return self.change(type=type, data=out, order=order, measure=measure,
                           decimals=self.decimals if type == "number" else None)
