"""End-to-end-proef: roept alle tools aan via de MCP-server en slicet de twee Fiat-onderhelften.

    uv run python tests/e2e_fiat.py            # alles behalve openen in de app
    uv run python tests/e2e_fiat.py --open     # opent daarna het project in Bambu Studio
    GEOMETRY_3MF=/pad/naar/fusion.3mf uv run python tests/e2e_fiat.py   # test ook een 3MF zonder instellingen

Er wordt niets geprint en niets naar de printer gestuurd. Uitvoer komt in work/.
"""
import asyncio
import json
import os
import sys

from bambu_mcp import server

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# Standaard: het project fiat-sleutelhoes naast deze map. Anders: FIAT_STL_DIR=/pad/naar/stl
STL_DIR = os.environ.get("FIAT_STL_DIR", os.path.join(os.path.dirname(ROOT), "fiat-sleutelhoes", "stl"))
PARTS = ["Fiat500-onder-ringoog.stl", "Fiat500-onder-airtag.stl"]
TOP = "Fiat500-boven.stl"
PRINTER = "Bambu Lab X1 Carbon 0.4 nozzle"
PROCESS = "0.20mm Standard @BBL X1C"
FILAMENT = "Generic PETG"
WORK = os.path.join(ROOT, "work")


async def call(name, **kw):
    res = await server.mcp.call_tool(name, kw)
    content = res[0] if isinstance(res, tuple) else res
    out = []
    for c in content:
        if c.type == "text":
            try:
                out.append(json.loads(c.text))
            except ValueError:
                out.append(c.text)
        else:
            out.append(f"<{c.type} {len(getattr(c, 'data', ''))} b64-tekens>")
    return out[0] if len(out) == 1 else out


def line(label, s):
    t = s["total"]
    print(f"  {label:<28} {t['print_time']:>9}  {t['filament_g']:>6.2f} g  {t['filament_m']:>5.2f} m  "
          f"lagen {[p['layers'] for p in s['plates']]}  steun gebruikt: {s['support_used']}  "
          f"waarschuwingen: {s['warnings'] or 'geen'}")


async def main():
    os.makedirs(WORK, exist_ok=True)
    stls = [os.path.join(STL_DIR, p) for p in PARTS]

    tools = await server.mcp.list_tools()
    print("tools:", [t.name for t in tools])

    r = await call("list_presets")
    print("list_presets():", len(r["printers"]), "printers")
    r = await call("list_presets", printer=PRINTER)
    print("list_presets(printer):", r["printers"][0]["default_process"], "|", r["printers"][0]["default_bed_type"],
          "|", len(r["processes"]), "processen,", len(r["filaments"]), "filamenten")
    assert any(p["name"] == PROCESS for p in r["processes"]) and any(f["name"] == FILAMENT for f in r["filaments"])
    r = await call("list_presets", printer=PRINTER, kind="filament", search="petg")
    print("  PETG:", [f["name"] for f in r["filaments"]][:8], "...")

    for s in stls:
        i = await call("model_info", path=s)
        o = i["objects"][0]
        print(f"model_info {o['name']}: {o['size_mm']} mm, {o['volume_cm3']} cm3, {o['triangles']} driehoeken, "
              f"{o['bodies']} lichaam, waterdicht: {o['manifold']}")

    project = os.path.join(WORK, "Fiat500-onder.3mf")
    p = await call("prepare_project", models=stls, printer=PRINTER, process=PROCESS, filament=FILAMENT, output=project)
    print("prepare_project:", json.dumps({k: p[k] for k in ("project", "bed_type", "plates") if k in p}, ensure_ascii=False),
          "| waarschuwingen:", p.get("warnings", "geen"))
    i = await call("model_info", path=project)
    print("model_info project:", i["project"]["printer"], "|", i["project"]["process"], "|", i["project"]["filaments"],
          "|", i["object_count"], "objecten")

    print("\nslice (Generic PETG, 0,20 mm Standard, X1 Carbon 0.4):")
    both = await call("slice", models=[project], output=os.path.join(WORK, "Fiat500-onder.gcode.3mf"))
    line("beide helften op één plaat", both)
    for s in stls:
        name = os.path.basename(s)[:-4]
        one = await call("slice", models=[s], printer=PRINTER, process=PROCESS, filament=FILAMENT,
                         output=os.path.join(WORK, name + ".gcode.3mf"))
        line(name, one)
    print("  instellingen:", both["printer"], "|", both["process"], "|", both["filaments"], "|", both["bed_type"],
          "| laag", both["layer_height"])

    # met steun en automatisch oriënteren: test losse instellingen en de reparatie van het project
    alt = os.path.join(WORK, "Fiat500-onder-airtag-steun.3mf")
    p2 = await call("prepare_project", models=[stls[1]], printer=PRINTER, filament=FILAMENT, output=alt,
                    orient=True, settings={"enable_support": True, "sparse_infill_density": "25%"})
    print("\nprepare_project(orient, steun aan):", p2.get("changed_settings"), "|", p2.get("repaired", "geen reparatie nodig"))
    s2 = await call("slice", models=[alt], output=alt[:-4] + ".gcode.3mf")
    line("airtag, georiënteerd + steun", s2)
    s3 = await call("slice", models=[project], settings={"wall_loops": 3}, output=os.path.join(WORK, "Fiat500-onder-3wanden.gcode.3mf"))
    line("beide, 3 wanden (override)", s3)

    # complete hoes: bovenhelft samen met een onderhelft op één plaat
    top = os.path.join(STL_DIR, TOP)
    i = await call("model_info", path=top)
    o = i["objects"][0]
    print(f"\nmodel_info {o['name']}: {o['size_mm']} mm, {o['volume_cm3']} cm3, waterdicht: {o['manifold']}")
    line("Fiat500-boven", await call("slice", models=[top], printer=PRINTER, process=PROCESS, filament=FILAMENT,
                                     output=os.path.join(WORK, "Fiat500-boven.gcode.3mf")))
    for variant, bottom in zip(("ringoog", "airtag"), stls):
        proj = os.path.join(WORK, f"Fiat500-hoes-{variant}.3mf")
        await call("prepare_project", models=[top, bottom], printer=PRINTER, process=PROCESS, filament=FILAMENT, output=proj)
        line(f"complete hoes ({variant})", await call("slice", models=[proj]))
        await call("render_plate", model=proj, view="iso", output=os.path.join(WORK, f"hoes-{variant}.png"))

    # kopieën, draaien en schalen per model
    multi = os.path.join(WORK, "Fiat500-ringoog-3x.3mf")
    p3 = await call("prepare_project", models=[{"path": stls[0], "copies": 3}, top], printer=PRINTER, filament=FILAMENT, output=multi)
    print("\nprepare_project(3 kopieën + boven):", p3["object_count"], "objecten op", len(p3["plates"]), "plaat")
    line("3x ringoog + boven", await call("slice", models=[multi]))
    line("ringoog omgekeerd", await call("slice", models=[{"path": stls[0], "rotate_x": 180}], printer=PRINTER, filament=FILAMENT,
                                         output=os.path.join(WORK, "proef-omgekeerd.gcode.3mf")))
    line("ringoog op 150%", await call("slice", models=[{"path": stls[0], "scale": 1.5}], printer=PRINTER, filament=FILAMENT,
                                       output=os.path.join(WORK, "proef-150.gcode.3mf")))

    # twee filamenten: boven in een andere kleur dan onder, en steun met een tweede filament
    duo = os.path.join(WORK, "Fiat500-hoes-tweekleurig.3mf")
    p4 = await call("prepare_project", models=[{"path": top, "filament": 2}, stls[0]], printer=PRINTER,
                    filament=[FILAMENT, "Bambu PETG Basic @BBL X1C"], filament_colors=["#F2F2F2", "#C62828"], output=duo)
    print("\nprepare_project(twee filamenten):", p4["filaments"], p4["filament_colors"])
    s4 = await call("slice", models=[duo])
    line("hoes ringoog, tweekleurig", s4)
    print("   per filament:", [(f["slot"], f["type"], f["color"], f["used_g"]) for f in s4["plates"][0]["filaments"]],
          "| wissels:", s4["plates"][0].get("filament_changes"))
    s5 = await call("slice", models=[stls[1]], printer=PRINTER, filament=[FILAMENT, "Bambu PETG Basic @BBL X1C"],
                    settings={"enable_support": True, "support_interface_filament": 2},
                    output=os.path.join(WORK, "proef-steun-tweede-filament.gcode.3mf"))
    line("airtag, steunlaag in filament 2", s5)

    # 3MF zonder Bambu-instellingen (zoals uit Fusion): alleen als er een is opgegeven
    geo = os.environ.get("GEOMETRY_3MF")
    if geo:
        g = await call("prepare_project", models=[geo], printer=PRINTER, filament=FILAMENT, output=os.path.join(WORK, "proef-geometrie.3mf"))
        print("\nprepare_project(3MF zonder instellingen):", g["object_count"], "objecten:", [m["model"] for m in g.get("models", [])])
        line("3MF zonder instellingen", await call("slice", models=[os.path.join(WORK, "proef-geometrie.3mf")]))
    else:
        print("\n3MF zonder instellingen: overgeslagen (zet GEOMETRY_3MF=/pad/naar/bestand.3mf)")

    for view in ("iso", "top"):
        png = os.path.join(WORK, f"plaat-{view}.png")
        r = await call("render_plate", model=project, view=view, output=png)
        print("render_plate:", r[0], r[1], os.path.getsize(png), "bytes")
    r = await call("render_plate", model=os.path.join(WORK, "Fiat500-onder.gcode.3mf"), view="iso_1",
                   output=os.path.join(WORK, "plaat-gesliced.png"))
    print("render_plate (geslicet):", r[0])

    # fouten horen een duidelijke melding te geven
    for label, kw in (("onbekend filament", dict(models=stls[:1], printer=PRINTER, filament="Generic PETX")),
                      ("verkeerd proces", dict(models=stls[:1], printer=PRINTER, filament=FILAMENT, process="0.20mm Standard @BBL A1")),
                      ("onbekende instelling", dict(models=stls[:1], printer=PRINTER, filament=FILAMENT, settings={"enable_suport": 1}))):
        try:
            await call("prepare_project", output=os.path.join(WORK, "fout.3mf"), **kw)
            print("FOUT VERWACHT maar niet gekregen:", label)
        except Exception as e:
            print(f"fout ({label}):", str(e)[:230])

    if "--open" in sys.argv:
        print("open_in_bambu_studio:", await call("open_in_bambu_studio", path=project))
    else:
        print("open_in_bambu_studio: overgeslagen (draai met --open)")


asyncio.run(main())
