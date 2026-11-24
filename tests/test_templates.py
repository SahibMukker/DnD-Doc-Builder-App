"""{{ }} templates: the safe evaluator (common.safe_eval) that replaced eval()."""
import textwrap

import pytest

from dnd_doc_builder.common import MAX_EXPRESSION, Character, TemplateError, safe_eval

CHARACTER = textwrap.dedent("""\
    name: Test Person
    player: Pat
    classes:
      - {class: Cleric, subclass: Life Domain, level: 4, hit_die: 8}
    abilities: {str: 15, dex: 11, con: 17, int: 9, wis: 20, cha: 9}
    save_proficiencies: [wis, cha]
    skill_proficiencies: {Medicine: Hermit}
    extra_skills:
      - {name: Instinct, ability: wis, proficient: false}
    ac: {value: 18}
    spellcasting:
      ability: wis
      prepared_count: 7
      slots: {1: 4, 2: 3}
      spells:
        - {name: Bless, level: 1, domain: true}
    vars: {long: "%s"}
    """) % ("x" * 1500)


@pytest.fixture(scope="module")
def ch(tmp_path_factory):
    d = tmp_path_factory.mktemp("char")
    (d / "character.yaml").write_text(CHARACTER, encoding="utf-8")
    return Character(d)


@pytest.mark.parametrize("text, want", [
    ("DC {{8 + pb + mod.cha}}", "DC 9"),
    ("{{dc}} / {{sgn(atk)}}", "15 / +7"),
    ("{{slots[1]}} and {{slots[2]}}", "4 and 3"),
    ("{{num(4.5 + mod.wis)}}", "9.5"),
    ("{{num(2.5 * pb)}}", "5"),
    ("{{5 * cleric_level}}", "20"),
    ("{{max(1, mod.wis)}}d8", "5d8"),
    ("{{half(level)}} {{floor(7 / 2)}} {{ceil(7 / 2)}} {{min(3, 2)}}", "2 3 4 2"),
    ("{{2 if cleric_level < 6 else 3 if cleric_level < 18 else 4}}", "2"),
    ("{{sgn(skill('Instinct'))}}", "+5"),
    ("{{skill_line('Instinct')}}", "You're not proficient, so it's d20 + your Wisdom modifier (+5)."),
    ("{{player}} {{ac}} {{hit_dice}} {{hp}}", "Pat 18 4d8 35"),
    ("{{sgn(initiative)}} {{speed}}", "+0 30"),
    ("{{-mod.int}} {{score.str * 15}}", "1 225"),
    ("{{'a' + 'b'}}", "ab"),
    ("no templates", "no templates"),
])
def test_templates(ch, text, want):
    assert ch.t(text) == want


@pytest.mark.parametrize("expr, problem", [
    # escape attempts
    ("().__class__", "only allowed directly on a name"),
    ("mod.__class__", "starts with _"),
    ("__import__('os')", "not allowed"),
    ("_x", "starts with _"),
    ("getattr(mod, 'wis')", "calling 'getattr' is not allowed"),
    ("eval('1')", "calling 'eval' is not allowed"),
    ("open('x')", "calling 'open' is not allowed"),
    ("mod.get('wis')", "calling 'Attribute' is not allowed"),
    ("mod.get", "unknown name mod.get"),
    ("9**9**9", "Pow is not allowed"),
    ("(lambda: 1)()", "not allowed"),
    ("[x for x in mod]", "ListComp is not allowed"),
    ("{x for x in mod}", "SetComp is not allowed"),
    ("f'{pb}'", "JoinedStr is not allowed"),
    ("sgn(*[1])", "not allowed"),
    ("max(1, key=sgn)", "keyword arguments are not allowed"),
    ("sgn", "is a helper: call it"),
    ("(pb := 3)", "NamedExpr is not allowed"),
    ("pb.real", "has no attributes"),
    ("slots[0:1]", "an index must be a single"),
    ("slots[pb]", "an index must be a single"),
    ("slots[9]", "unknown entry"),
    ("mod", "result must be text or a number"),
    ("'a' * 3", "needs two numbers"),
    ("pb % 2", "Mod is not allowed"),
    ("pb // 2", "FloorDiv is not allowed"),
    ("not pb", "Not is not allowed"),
    ("pb and dc", "BoolOp is not allowed"),
    ("None", "not allowed"),
    ("True", "not allowed"),
    ("b'x'", "not allowed"),
    ("pb in mod", "comparison In is not allowed"),
    ("pb / 0", "division by zero"),
    ("1000 * 1000 * 1000", "over the 1,000,000 limit"),
    ("10000000", "over the 1,000,000 limit"),
    ("long + long", "over the 2,000-character limit"),
    ("skill('Nope')", "skill(): KeyError"),
    ("half(1.5)", "half(): TypeError"),
    ("nope", "unknown name 'nope'"),
    ("1 +", "not a valid expression"),
    ("+ 1" + " + 1" * 60, f"over the {MAX_EXPRESSION} limit"),
])
def test_refused(ch, expr, problem):
    with pytest.raises(TemplateError, match=None) as e:
        safe_eval(expr, ch.ns())
    assert problem in str(e.value), str(e.value)


def test_error_names_where(ch):
    with pytest.raises(TemplateError) as e:
        ch.t("DC {{nope}}", where="v2/attacks.yaml block 3")
    assert str(e.value).startswith("v2/attacks.yaml block 3: {{nope}}: unknown name 'nope'")


def test_no_eval_in_common():
    import inspect

    from dnd_doc_builder import common
    import re
    assert not re.search(r"(?<![\w.])eval\(", inspect.getsource(common))


# ---------------------------------------------------------------- const(): the rule-constant marker (Phase 3b)
def test_const_prints_its_number_exactly_like_the_literal(ch):
    assert ch.md("Con save, DC {{const(10)}} or half the damage") == ch.md("Con save, DC 10 or half the damage")
    assert safe_eval("const(30)", {}) == 30


@pytest.mark.parametrize("expr", ["const(pb)", "const(1.5)", "const(10, 2)", "const()", "const(-1)",
                                  "const('10')", "const(5 + 5)", "const(True)"])
def test_const_takes_one_whole_number_literal(expr):
    with pytest.raises(TemplateError, match="const"):
        safe_eval(expr, {"pb": 2})
