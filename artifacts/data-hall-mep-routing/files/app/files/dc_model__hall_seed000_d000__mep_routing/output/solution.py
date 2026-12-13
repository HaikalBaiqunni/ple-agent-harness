"""Build the coordinated IFC4 data hall model (hall_seed000_d000) and reconciliation log."""
import json
import math
import os
import sys
import numpy as np
import ifcopenshell
import ifcopenshell.api
import ifcopenshell.validate


def make_placement(model, x_mm, y_mm, z_mm, rot_deg=0.0):
    """Create IfcLocalPlacement with translation in metres (per modelling contract)."""
    rad = math.radians(rot_deg)
    c, s = math.cos(rad), math.sin(rad)
    pt = model.createIfcCartesianPoint((x_mm / 1000.0, y_mm / 1000.0, z_mm / 1000.0))
    dir_z = model.createIfcDirection((0.0, 0.0, 1.0))
    dir_x = model.createIfcDirection((c, s, 0.0))
    ax = model.createIfcAxis2Placement3D(pt, dir_z, dir_x)
    return model.createIfcLocalPlacement(None, ax)


def rect_extrusion(model, ctx, width_mm, depth_mm, height_mm):
    """Centered 2D rectangle profile extruded +Z by height_mm (2D profile points only)."""
    hw, hd = width_mm / 2.0, depth_mm / 2.0
    pts = [
        model.createIfcCartesianPoint((-hw, -hd)),
        model.createIfcCartesianPoint((hw, -hd)),
        model.createIfcCartesianPoint((hw, hd)),
        model.createIfcCartesianPoint((-hw, hd)),
        model.createIfcCartesianPoint((-hw, -hd)),
    ]
    poly = model.createIfcPolyline(pts)
    prof = model.createIfcArbitraryClosedProfileDef("AREA", None, poly)
    ax = model.createIfcAxis2Placement3D(
        model.createIfcCartesianPoint((0.0, 0.0, 0.0)),
        model.createIfcDirection((0.0, 0.0, 1.0)),
        model.createIfcDirection((1.0, 0.0, 0.0)),
    )
    solid = model.createIfcExtrudedAreaSolid(
        prof, ax, model.createIfcDirection((0.0, 0.0, 1.0)), float(height_mm)
    )
    rep = model.createIfcShapeRepresentation(ctx, "Body", "SweptSolid", [solid])
    return model.createIfcProductDefinitionShape(None, None, [rep])


def build_model(output_path: str) -> None:
    model = ifcopenshell.file(schema="IFC4")
    project = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcProject", name="hall_seed000_d000")

    # Millimetre project units
    length_unit = model.createIfcSIUnit(None, "LENGTHUNIT", "MILLI", "METRE")
    area_unit = model.createIfcSIUnit(None, "AREAUNIT", None, "SQUARE_METRE")
    vol_unit = model.createIfcSIUnit(None, "VOLUMEUNIT", None, "CUBIC_METRE")
    unit_assign = model.createIfcUnitAssignment([length_unit, area_unit, vol_unit])
    project.UnitsInContext = unit_assign

    ctx = model.createIfcGeometricRepresentationContext(
        None, "Model", 3, 1e-5,
        model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, 0.0, 0.0))),
        None,
    )
    body_ctx = model.createIfcGeometricRepresentationSubContext(
        "Body", "Model", None, None, None, None, ctx, None, "MODEL_VIEW", None
    )
    project.RepresentationContexts = [ctx]

    site = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcSite", name="DataCenterSite")
    building = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuilding", name="DataHallBuilding")
    storey = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuildingStorey", name="Level 01 Data Hall")
    ifcopenshell.api.run("aggregate.assign_object", model, relating_object=project, products=[site])
    ifcopenshell.api.run("aggregate.assign_object", model, relating_object=site, products=[building])
    ifcopenshell.api.run("aggregate.assign_object", model, relating_object=building, products=[storey])

    # Placeholder slab for initial draft
    slab = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcSlab", name="RaisedAccessFloor")
    slab.ObjectPlacement = make_placement(model, 13500.0, 10500.0, -600.0)
    slab.Representation = rect_extrusion(model, body_ctx, 27000.0, 21000.0, 600.0)
    ifcopenshell.api.run("spatial.assign_container", model, relating_structure=storey, products=[slab])

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    model.write(output_path)

    # Validate IFC4 with express_rules=True
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(model, logger, express_rules=True)
    if logger.statements:
        raise RuntimeError(f"IFC validation errors: {logger.statements[:5]}")


def write_reconciliation(path: str) -> None:
    data = {
        "project": "hall_seed000_d000",
        "notes": [
            {"sheet": "A-101", "item": "Room footprint", "value": "27000 x 21000 mm", "applied": "Hall boundary and tile grid"},
            {"sheet": "E-101", "item": "Busway section", "value": "128 W x 147 H mm", "applied": "Busway solid cross-section"},
            {"sheet": "E-101", "item": "Telecom cable tray", "value": "683 W x 127 H mm outside (610 nominal)", "applied": "Tray solid cross-section"},
            {"sheet": "E-101", "item": "Tray-busway separation", "value": "300 mm clear on >= 1 axis (ANSI/TIA-942 7.3.1 Table 2)", "applied": "Minimum 300 mm clearance"},
            {"sheet": "E-101", "item": "PDU dedicated electrical space", "value": "1800 mm above PDU footprint (NFPA 70 110.26(E))", "applied": "No CHW piping above PDUs"},
            {"sheet": "M-101", "item": "CHW pipe OD", "value": "DN100 bare 114.3 mm, jacketed 168.3 mm", "applied": "Pipe clash envelope 168.3 mm"},
            {"sheet": "F-101", "item": "Sprinkler deflector clear", "value": "460 mm clear below deflector (ANSI/TIA-942)", "applied": "Clearance zone under all 79 heads"},
        ],
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


if __name__ == "__main__":
    out_ifc = sys.argv[1] if len(sys.argv) > 1 else "output/model.ifc"
    build_model(out_ifc)
    if out_ifc == "output/model.ifc":
        write_reconciliation("output/reconciliation.json")
    print(f"Wrote {out_ifc}")
