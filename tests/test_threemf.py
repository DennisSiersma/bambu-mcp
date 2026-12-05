import json
import zipfile
from xml.etree import ElementTree as ET

from bambu_mcp import threemf

BROKEN = '''<?xml version="1.0" encoding="UTF-8"?>
<config>
  <object id="4">
    <metadata key="name" value="deel.stl"/>
    <metadata key="bridge_speed" value="50,50"/>
    <metadata key="compatible_printers" value=""Bambu Lab X1 Carbon 0.4 nozzle";"Bambu Lab P1S 0.4 nozzle""/>
    <metadata key="extruder" value="1"/>
    <metadata face_count="12"/>
    <part id="1" subtype="normal_part">
      <metadata key="name" value="deel.stl"/>
      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>
    </part>
  </object>
  <plate>
    <metadata key="plater_id" value="1"/>
    <metadata key="plater_name" value=""/>
    <model_instance>
      <metadata key="object_id" value="4"/>
    </model_instance>
  </plate>
</config>
'''


def test_clean_model_settings_makes_valid_xml():
    cleaned, removed = threemf.clean_model_settings(BROKEN)
    assert removed == 2
    root = ET.fromstring(cleaned)
    keys = [m.get("key") for m in root.find("object").findall("metadata")]
    assert keys == ["name", "extruder", None]
    assert root.find("object/part").findall("metadata")[1].get("key") == "matrix"  # onderdelen blijven heel
    assert threemf.clean_model_settings(cleaned) == (cleaned, 0)


def test_repair_project_records_changed_settings(tmp_path):
    f = tmp_path / "p.3mf"
    ps = {"filament_settings_id": ["Generic PETG"], "different_settings_to_system": ["wall_loops", "", ""]}
    with zipfile.ZipFile(f, "w") as z:
        z.writestr(threemf.MODEL_SETTINGS, BROKEN)
        z.writestr(threemf.PROJECT_SETTINGS, json.dumps(ps))
        z.writestr("3D/3dmodel.model", "<model/>")
    report = threemf.repair_project(f, {"process": ["enable_support"], "filament": [], "machine": []})
    assert report["object_settings_removed"] == 2
    assert threemf.project_settings(f)["different_settings_to_system"] == ["enable_support;wall_loops", "", ""]
    assert threemf.plates(f) == [{"plate": 1, "name": "", "objects": ["deel.stl"]}]
    with zipfile.ZipFile(f) as z:
        assert z.read("3D/3dmodel.model") == b"<model/>" and z.testzip() is None
