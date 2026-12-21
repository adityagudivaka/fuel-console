"""Tiny in-memory stand-in for the parts of google-cloud-firestore this app uses.

Supports collection()/document() chains, where(filter=FieldFilter) with == >= <= > < !=,
order_by(direction=), limit(), stream(), get(), set(merge=), update(), delete(),
add(), batch().commit() and recursive_delete().  Documents are stored by full path.
"""
import copy
import itertools

_ids = itertools.count(1)


class Snap:
    def __init__(self, ref, data):
        self.reference, self.id = ref, ref.id
        self._data = copy.deepcopy(data)

    @property
    def exists(self):
        return self._data is not None

    def to_dict(self):
        return copy.deepcopy(self._data)


class DocRef:
    def __init__(self, client, path):
        self._c, self.path = client, path
        self.id = path.rsplit("/", 1)[-1]

    def collection(self, name):
        return ColRef(self._c, f"{self.path}/{name}")

    def get(self, *a, **k):
        return Snap(self, self._c.docs.get(self.path))

    def set(self, data, merge=False):
        cur = self._c.docs.get(self.path)
        if merge and cur is not None:
            cur = {**cur, **copy.deepcopy(data)}
        else:
            cur = copy.deepcopy(data)
        self._c.docs[self.path] = cur

    def update(self, data):
        if self.path not in self._c.docs:
            raise KeyError(f"No document to update: {self.path}")
        self._c.docs[self.path].update(copy.deepcopy(data))

    def delete(self):
        self._c.docs.pop(self.path, None)


_OPS = {"==": lambda a, b: a == b, "!=": lambda a, b: a != b,
        ">=": lambda a, b: a is not None and a >= b, "<=": lambda a, b: a is not None and a <= b,
        ">": lambda a, b: a is not None and a > b, "<": lambda a, b: a is not None and a < b}


class Query:
    def __init__(self, client, path, filters=(), order=None, lim=None):
        self._c, self._path = client, path
        self._filters, self._order, self._lim = list(filters), order, lim

    def _clone(self, **k):
        q = Query(self._c, self._path, self._filters, self._order, self._lim)
        for n, v in k.items():
            setattr(q, n, v)
        return q

    def where(self, field_path=None, op_string=None, value=None, *, filter=None):
        if filter is not None:
            field_path, op_string, value = filter.field_path, filter.op_string, filter.value
        return self._clone(_filters=self._filters + [(field_path, op_string, value)])

    def order_by(self, field, direction="ASCENDING"):
        return self._clone(_order=(field, str(direction).upper().startswith("DESC")))

    def limit(self, n):
        return self._clone(_lim=n)

    def stream(self):
        prefix = self._path + "/"
        out = []
        for p, d in self._c.docs.items():
            if p.startswith(prefix) and "/" not in p[len(prefix):]:
                try:
                    if all(_OPS[o](d.get(f), v) for f, o, v in self._filters):
                        out.append(Snap(DocRef(self._c, p), d))
                except TypeError:
                    continue
        if self._order:
            f, desc = self._order
            out = [s for s in out if s._data.get(f) is not None]
            out.sort(key=lambda s: s._data[f], reverse=desc)
        if self._lim is not None:
            out = out[:self._lim]
        return iter(out)

    get = lambda self, *a, **k: list(self.stream())  # noqa: E731


class ColRef(Query):
    def __init__(self, client, path):
        super().__init__(client, path)
        self.id = path.rsplit("/", 1)[-1]

    def document(self, doc_id=None):
        return DocRef(self._c, f"{self._path}/{doc_id or f'auto{next(_ids):06d}'}")

    def add(self, data):
        ref = self.document()
        ref.set(data)
        return None, ref


class Batch:
    def __init__(self):
        self._ops = []

    def set(self, ref, data, merge=False):
        self._ops.append(lambda: ref.set(data, merge=merge))

    def update(self, ref, data):
        self._ops.append(lambda: ref.update(data))

    def delete(self, ref):
        self._ops.append(ref.delete)

    def commit(self):
        for op in self._ops:
            op()
        self._ops = []


class FakeClient:
    def __init__(self):
        self.docs = {}

    def collection(self, name):
        return ColRef(self, name)

    def batch(self):
        return Batch()

    def recursive_delete(self, ref):
        for p in [p for p in self.docs if p == ref.path or p.startswith(ref.path + "/")]:
            del self.docs[p]

    # helpers for tests
    def paths(self, prefix=""):
        return sorted(p for p in self.docs if p.startswith(prefix))
