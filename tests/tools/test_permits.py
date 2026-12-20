import pytest

from lotwise.tools.permits import permit_checklist


def _items(result):
    return [i for stage in result["stages"] for i in stage["items"]]


def test_internal_checklist_has_core_items_in_order():
    ids = [i["id"] for i in _items(permit_checklist("internal"))]
    assert ids[0] == "confirm_zoning"
    assert {"water_pipe_form", "floor_plans", "apply_online", "address"} <= set(ids)
    assert "tarion" not in ids and "fire_path" not in ids


def test_detached_checklist_adds_fire_path_grading_and_tarion():
    items = {i["id"]: i for i in _items(permit_checklist("detached"))}
    assert {"fire_path", "grading", "tarion", "hvac"} <= set(items)
    assert "45.0 m" in items["fire_path"]["detail"]
    assert items["grading"]["required"] == "if_applicable"


def test_every_item_cites_a_city_https_source_and_is_unverified():
    for t in ("internal", "detached"):
        for item in _items(permit_checklist(t)):
            assert item["source_url"].startswith("https://www.hamilton.ca/")
            assert item["verified"] is False


def test_unknown_suite_type_raises():
    with pytest.raises(ValueError):
        permit_checklist("tiny_home")
