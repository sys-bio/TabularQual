"""The colon format keeps an equality against a level of 1 or more.

`A:N` is read back as `A >= N` (`expr_parser.parse`, and the help of
`--colon-format`), so it is not a form of `A = N`: for a species whose
maximum level is above N the two differ. `sbml_reader` keeps `X == 1`
explicit for a multi-valued species for that reason, and the colon writer
has to keep it too.
"""

import itertools
import re
from pathlib import Path

import pytest

from tabularqual.expr_parser import parse
from tabularqual.spreadsheet_writer import _convert_rule_to_colon


def _truth_table(rule: str, max_levels: dict[str, int]) -> dict[tuple[int, ...], bool]:
    """The value of a rule over every level combination of its species."""
    ast = parse(rule, set(max_levels))

    def value(node, state: dict[str, int]) -> bool:
        kind = node[0]
        if kind == "id":
            return state[node[1]] >= 1
        if kind == "not_species":
            return state[node[1]] == 0
        if kind == "ge":
            return state[node[1]] >= node[2]
        if kind == "gt":
            return state[node[1]] > node[2]
        if kind == "lt":
            return state[node[1]] < node[2]
        if kind == "le":
            return state[node[1]] <= node[2]
        if kind == "eq":
            return state[node[1]] == node[2]
        if kind == "neq":
            return state[node[1]] != node[2]
        if kind == "and":
            return value(node[1], state) and value(node[2], state)
        if kind == "or":
            return value(node[1], state) or value(node[2], state)
        if kind == "xor":
            return value(node[1], state) != value(node[2], state)
        if kind == "not":
            return not value(node[1], state)
        raise AssertionError(f"unhandled node {node}")

    names = sorted(max_levels)
    table = {}
    for combo in itertools.product(*[range(max_levels[n] + 1) for n in names]):
        table[combo] = value(ast, dict(zip(names, combo)))
    return table


@pytest.mark.parametrize(
    ("rule", "max_levels"),
    [
        ("A = 2", {"A": 3}),
        ("A == 2", {"A": 3}),
        ("A = 1", {"A": 2}),
        ("A == 1", {"A": 2}),
        ("A = 0", {"A": 2}),
        ("A >= 2", {"A": 3}),
        ("A < 2", {"A": 3}),
        ("A = 2 & B = 1", {"A": 3, "B": 2}),
        ("A:3 & B == 1", {"A": 3, "B": 2}),
    ],
)
def test_the_colon_form_of_a_rule_has_its_truth_values(
    rule: str, max_levels: dict[str, int]
) -> None:
    """Converting a rule to the colon format does not change what it states."""
    colon = _convert_rule_to_colon(rule)
    before = _truth_table(rule, max_levels)
    after = _truth_table(colon, max_levels)
    names = sorted(max_levels)
    differences = [
        (dict(zip(names, combo)), before[combo], after[combo])
        for combo in before
        if before[combo] != after[combo]
    ]
    assert not differences, (
        f"'{rule}' became '{colon}', which differs at {differences} "
        f"(levels {max_levels})"
    )


def test_an_equality_against_a_level_is_not_written_as_a_colon() -> None:
    """An equality keeps its operator; only `= 0`, which is `!A`, converts."""
    assert _convert_rule_to_colon("A = 2") == "A = 2"
    assert _convert_rule_to_colon("A == 2") == "A == 2"
    assert _convert_rule_to_colon("A = 1") == "A = 1"
    assert _convert_rule_to_colon("A == 0") == "!A"
    assert _convert_rule_to_colon("A = 0") == "!A"
    # the inequalities still take the colon notation
    assert _convert_rule_to_colon("A >= 2") == "A:2"
    assert _convert_rule_to_colon("A >= 1") == "A"
    assert _convert_rule_to_colon("A < 2") == "!A:2"


def test_an_equality_of_a_multivalued_species_survives_the_colon_round_trip(
    tmp_path: Path,
) -> None:
    """`eq` of a multi-valued species is still `eq` after a colon round trip.

    The model is the multi-value example of the repository with one condition
    on `CI` (maximum level 2) changed to `CI = 1`, which `A:1` cannot state.
    """
    from tabularqual import convert_sbml_to_spreadsheet, convert_spreadsheet_to_sbml

    source = (
        Path(__file__).parent.parent
        / "examples"
        / "ThieffryThomas1995"
        / "ThieffryThomas1995_multivalue.sbml"
    )
    original = source.read_text(encoding="utf-8")
    geq_ci = (
        "                <apply>\n"
        "                  <lt/>\n"
        "                  <ci> CI </ci>\n"
        '                  <cn type="integer"> 2 </cn>\n'
        "                </apply>"
    )
    eq_ci = (
        "                <apply>\n"
        "                  <eq/>\n"
        "                  <ci> CI </ci>\n"
        '                  <cn type="integer"> 1 </cn>\n'
        "                </apply>"
    )
    assert geq_ci in original, "the example model changed shape"
    model_path = tmp_path / "eq_variant.sbml"
    model_path.write_text(original.replace(geq_ci, eq_ci, 1), encoding="utf-8")

    prefix = tmp_path / "out"
    convert_sbml_to_spreadsheet(
        str(model_path),
        str(prefix),
        rule_format="colon",
        output_csv=True,
        validate=False, print_messages=False,
    )
    rules = (tmp_path / "out_Transitions.csv").read_text(encoding="utf-8")
    assert "CI == 1" in rules or "CI = 1" in rules, (
        f"the equality was written as a colon:\n{rules}"
    )

    back = tmp_path / "back.sbml"
    convert_spreadsheet_to_sbml(
        str(tmp_path / "out_Species.csv"), str(back), validate=False, print_messages=False
    )
    written = back.read_text(encoding="utf-8")
    eq_terms = re.findall(
        r"<eq/>\s*<ci>\s*CI\s*</ci>\s*<cn[^>]*>\s*1\s*</cn>", written
    )
    assert eq_terms, f"the equality on CI was lost:\n{written}"
