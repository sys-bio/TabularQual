import libsbml
import pytest

from tabularqual import convert_sbml_to_spreadsheet, convert_spreadsheet_to_sbml
from tabularqual.sbml_writer import write_sbml
from tabularqual.types import ModelInfo, QualModel, Species, Transition


def _model(transitions: list[tuple[str | None, str, int]]) -> QualModel:
    """Build a model from (transition ID, target, level) rows."""
    targets = {target for _, target, _ in transitions}
    return QualModel(
        model=ModelInfo(model_id="MRE", name="Minimal reproducible example"),
        species={
            sid: Species(species_id=sid, name=None, compartment=None, max_level=3)
            for sid in sorted(targets | {"X"})
        },
        transitions=[
            Transition(transition_id=tid, name=None, target=target, level=level, rule=f"X >= {level}")
            for tid, target, level in transitions
        ],
        interactions=[],
    )


def _transition_ids(sbml: str) -> list[str]:
    document = libsbml.readSBMLFromString(sbml)
    document.checkConsistency()
    assert document.getNumErrors(libsbml.LIBSBML_SEV_ERROR) == 0, document.getErrorLog().toString()
    qual = document.getModel().getPlugin("qual")
    return [qual.getTransition(i).getId() for i in range(qual.getNumTransitions())]


@pytest.mark.parametrize(
    ("transitions", "expected"),
    [
        # A number at the end of the ID is not a level if the target has one row
        ([("tr_S_1", "A", 1), ("tr_S_2", "B", 1), ("tr_S_12", "C", 1)], ["tr_S_1", "tr_S_2", "tr_S_12"]),
        # One row per level
        ([("tr_A_1", "A", 1), ("tr_A_2", "A", 2)], ["tr_A"]),
        ([("tr_S_7_2", "A", 2), ("tr_S_7_3", "A", 3), ("tr_S_8", "B", 1)], ["tr_S_7", "tr_S_8"]),
        # Several rows for the same level
        ([("tr_A_1", "A", 1), ("tr_A_1_1", "A", 1)], ["tr_A"]),
        # Rows with an ID that does not contain the level
        ([("tr_S_7", "A", 1), ("tr_S_7_1", "A", 2)], ["tr_S_7"]),
        ([(None, "A", 1)], ["tr_A"]),
    ],
)
def test_transition_ids_written_to_sbml(transitions, expected):
    sbml, _ = write_sbml(_model(transitions), print_messages=False)
    assert _transition_ids(sbml) == expected


def test_transition_ids_survive_a_round_trip(tmp_path):
    transitions = [("tr_S_1", "A", 1), ("tr_S_2", "B", 1), ("tr_S_3_1", "C", 1), ("tr_S_3_2", "C", 2)]
    first, _ = write_sbml(_model(transitions), print_messages=False)
    (tmp_path / "first.sbml").write_text(first, encoding="utf-8")

    convert_sbml_to_spreadsheet(
        str(tmp_path / "first.sbml"), str(tmp_path / "table.xlsx"), print_messages=False, validate=False
    )
    convert_spreadsheet_to_sbml(
        str(tmp_path / "table.xlsx"), str(tmp_path / "second.sbml"), print_messages=False, validate=False
    )

    second = (tmp_path / "second.sbml").read_text(encoding="utf-8")
    assert _transition_ids(second) == _transition_ids(first) == ["tr_S_1", "tr_S_2", "tr_S_3"]
