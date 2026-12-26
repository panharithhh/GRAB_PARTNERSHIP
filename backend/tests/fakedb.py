"""A tiny in-memory stand-in for the Supabase client, so the real queries run in tests."""


class Query:
    def __init__(self, rows: list[dict]):
        self.all, self.tests, self.op, self.value = rows, [], "select", None
        self.sort, self.count, self.unique = [], None, None

    def select(self, *_):
        return self

    def insert(self, row):
        self.op, self.value = "insert", row
        return self

    def update(self, row):
        self.op, self.value = "update", row
        return self

    def upsert(self, row, on_conflict, ignore_duplicates=False):
        self.op, self.value, self.unique = "upsert", row, on_conflict
        return self

    def _where(self, test):
        self.tests.append(test)
        return self

    def eq(self, k, v):
        return self._where(lambda r: r.get(k) == v)

    def in_(self, k, v):
        return self._where(lambda r: r.get(k) in v)

    def lt(self, k, v):
        return self._where(lambda r: r.get(k) is not None and r[k] < v)

    def lte(self, k, v):
        return self._where(lambda r: r.get(k) is not None and r[k] <= v)

    def gte(self, k, v):
        return self._where(lambda r: r.get(k) is not None and r[k] >= v)

    def is_(self, k, _null):
        return self._where(lambda r: r.get(k) is None)

    def order(self, k, desc=False):
        self.sort.append((k, desc))
        return self

    def limit(self, n):
        self.count = n
        return self

    def execute(self):
        if self.op == "insert" or (self.op == "upsert" and not any(r.get(self.unique) == self.value[self.unique] for r in self.all)):
            row = {"id": len(self.all) + 1, **self.value}
            self.all.append(row)
            found = [row]
        elif self.op == "upsert":
            found = []
        else:
            found = [r for r in self.all if all(t(r) for t in self.tests)]
            if self.op == "update":
                for r in found:
                    r.update(self.value)
        for k, desc in reversed(self.sort):
            found = sorted(found, key=lambda r: r.get(k) or "", reverse=desc)
        data = [dict(r) for r in found[: self.count]]
        return type("Result", (), {"data": data})()


class FakeDB:
    def __init__(self, **tables):
        self.tables = tables

    def table(self, name):
        return Query(self.tables.setdefault(name, []))
