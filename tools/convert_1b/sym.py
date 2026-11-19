"""Symbolic values for tracing a Python content script: a number taken from `ch` keeps the template
expression it came from, so an f-string like f"DC {ch.dc}" comes out as "DC {{dc}}".

  Sym("mod.wis") + 3         -> Sym("mod.wis + 3")
  f"{4.5 + ch.mod.wis:g}"    -> "{{num(4.5 + mod.wis)}}"
  sgn(ch.atk)                -> Sym("sgn(atk)")
  ch.spellcasting["slots"][1] -> Sym("slots[1]")

Dim is a layout length built from CW / inch / half (0.18 * CW, 3 * inch, half + 10).
"""
from __future__ import annotations

ATOM, MUL, ADD, NEG = 100, 20, 10, 30


def _expr(v, prec_needed, right=False):
    if isinstance(v, Sym):
        s, p = v.expr, v.prec
    elif isinstance(v, (int, float)) and not isinstance(v, bool):
        s, p = repr(v), ATOM if v >= 0 else NEG
    else:
        raise TypeError(f"can't use {v!r} in a template expression")
    if p < prec_needed or (right and p == prec_needed):
        return f"({s})"
    return s


class Sym:
    def __init__(self, expr, prec=ATOM):
        self.expr, self.prec = expr, prec

    def _bin(self, other, op, prec, swap=False, commutative=True):
        a, b = (other, self) if swap else (self, other)
        return Sym(f"{_expr(a, prec)} {op} {_expr(b, prec, right=not commutative)}", prec)

    def __add__(self, o): return self._bin(o, "+", ADD)
    def __radd__(self, o): return self._bin(o, "+", ADD, swap=True)
    def __sub__(self, o): return self._bin(o, "-", ADD, commutative=False)
    def __rsub__(self, o): return self._bin(o, "-", ADD, swap=True, commutative=False)
    def __mul__(self, o): return self._bin(o, "*", MUL)
    def __rmul__(self, o): return self._bin(o, "*", MUL, swap=True)
    def __truediv__(self, o): return self._bin(o, "/", MUL, commutative=False)
    def __rtruediv__(self, o): return self._bin(o, "/", MUL, swap=True, commutative=False)
    def __neg__(self): return Sym(f"-{_expr(self, NEG)}", NEG)

    def __format__(self, spec):
        if spec == "":
            return "{{" + self.expr + "}}"
        if spec == "g":
            return "{{num(" + self.expr + ")}}"
        raise ValueError(f"format spec {spec!r} has no template equivalent")

    def __str__(self):
        return "{{" + self.expr + "}}"

    def __repr__(self):
        return f"Sym({self.expr!r})"

    def __bool__(self):
        raise TypeError(f"the script branches on {self.expr}: convert this by hand")

    def __eq__(self, o):
        return isinstance(o, Sym) and o.expr == self.expr

    def __hash__(self):
        return hash(self.expr)


def call(fn, *args):
    return Sym(f"{fn}({', '.join(_expr(a, 0) for a in args)})")


class SymMap:
    """mod / score / save: attribute access gives Sym('mod.wis')."""

    def __init__(self, name):
        self._name = name

    def __getattr__(self, k):
        if k.startswith("_"):
            raise AttributeError(k)
        return Sym(f"{self._name}.{k}")


class _Slots:
    def __getitem__(self, k):
        return Sym(f"slots[{int(k)}]")


class _Spellcasting:
    def __getitem__(self, k):
        if k == "slots":
            return _Slots()
        if k == "prepared_count":
            return Sym("prepared")
        raise KeyError(f"spellcasting[{k!r}] has no template name")


class SymCharacter:
    """Stands in for `ch` while tracing. Every number the content reads becomes a Sym."""

    def __init__(self, real):
        self._real = real
        self.dc, self.atk, self.pb, self.level = Sym("dc"), Sym("atk"), Sym("pb"), Sym("level")
        self.mod, self.score, self.save = SymMap("mod"), SymMap("score"), SymMap("save")
        self.spellcasting = _Spellcasting()
        self.player = Sym("player")
        self.name, self.short = Sym("name"), Sym("short")

    def __getattr__(self, k):
        raise AttributeError(f"ch.{k} has no template equivalent: convert by hand")


def sgn(v):
    if isinstance(v, Sym):
        return call("sgn", v)
    v = int(v)
    return f"+{v}" if v >= 0 else str(v)


class Dim:
    """A layout length: k * unit + off, unit in CW / inch / half."""

    def __init__(self, unit, k=1.0, off=0):
        self.unit, self.k, self.off = unit, k, off

    def __rmul__(self, k):
        assert self.off == 0 and self.k == 1.0
        return Dim(self.unit, k)

    __mul__ = __rmul__

    def __add__(self, n):
        return Dim(self.unit, self.k, self.off + n)

    def __sub__(self, n):
        return Dim(self.unit, self.k, self.off - n)

    def __eq__(self, o):
        return isinstance(o, Dim) and (o.unit, o.k, o.off) == (self.unit, self.k, self.off)

    def __repr__(self):
        return f"Dim({self.unit}, {self.k}, {self.off})"

    def length(self):
        """As a content Length: '0.55cw', '3.2in'."""
        if self.off:
            raise ValueError(f"{self!r} has no Length form")
        s = format(self.k, "g")
        assert float(s) == self.k, self
        return f"{s}{'cw' if self.unit == 'CW' else 'in'}" if self.unit in ("CW", "inch") else None
