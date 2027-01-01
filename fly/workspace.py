"""A workspace: the open tables, and the script that repeats everything done to them."""

from .commands import code
from .errors import StatError, suggest


class Workspace:
    def __init__(self):
        self.tables = []
        self.log = []
        self.reports = 0  # how many reports have been given a variable here
        self.last_opened = None  # the path of the last file opened
        self.last_folder = None  # the folder it was in, unless it was the sample data
        self.naming = None  # the variable a script is about to put the next new table in

    def add(self, table):
        """Take in a table, giving it a name and a variable that nothing else is using."""
        wanted, self.naming = self.naming, None
        if wanted:
            for old in [t for t in self.tables if t.variable == wanted]:
                self.tables.remove(old)
        table.workspace = self
        names, variables = [t.name for t in self.tables], [t.variable for t in self.tables]
        name, i = table.name, 2
        while name in names:
            name, i = f"{table.name} {i}", i + 1
        opened = table._saved is table._state
        table._set(name=name)
        if opened:
            table._saved = table._state
        from .commands import variable_name
        base = wanted or variable_name(name)
        table.variable, i = base, 2
        while table.variable in variables:
            table.variable, i = f"{base}_{i}", i + 1
        self.tables.append(table)
        origin = table.origin or f"table({code(table.name)}, {contents(table)})"
        self.log.append(f"{table.variable} = {origin}")
        return table

    def remove(self, table):
        if table in self.tables:
            self.tables.remove(table)

    def free_report_name(self):
        """A variable for a report that a script gave no name, for use in the script that is kept."""
        self.reports += 1
        while self.variable(f"report_{self.reports}"):
            self.reports += 1
        return f"report_{self.reports}"

    def check_free(self, name, table):
        if any(t.name == name for t in self.tables if t is not table):
            raise StatError(f'There is already a table called "{name}".')

    def find(self, name):
        """The table with this name or variable."""
        for t in self.tables:
            if name in (t.name, t.variable):
                return t
        raise StatError(f'There is no open table called "{name}".{suggest(name, [t.name for t in self.tables])}')

    def variable(self, name):
        return next((t for t in self.tables if t.variable == name), None)

    @property
    def script(self):
        return "\n".join(self.log) + ("\n" if self.log else "")


def contents(table):
    """A table's values, written as the second setting of table(...)."""
    return code({c: table.column_values(c) for c in table.column_names})
