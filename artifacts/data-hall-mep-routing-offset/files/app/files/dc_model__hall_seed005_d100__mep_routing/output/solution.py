#!/usr/bin/env python3
"""
Coordinated Data Hall MEP Model Builder (hall_seed005_d100)
Generates IFC4 model at sys.argv[1] (default: output/model.ifc)
and reconciliation log at output/reconciliation.json.
"""
import json
import math
import os
import sys
import numpy as np
import ifcopenshell
import ifcopenshell.api
import ifcopenshell.guid
import ifcopenshell.validate


def make_placement(f, x_mm, y_mm, z_mm, rot_deg=0.0):
    """Create IfcLocalPlacement with translation in metres (per modelling contract)."""
    rad = math.radians(rot_deg)
    c, s = math.cos(rad), math.sin(rad)
    pt = f.createIfcCartesianPoint((float(x_mm) / 1000.0, float(y_mm) / 1000.0, float(z_mm) / 1000.0))
    dir_z = f.createIfcDirection((0.0, 0.0, 1.0))
    dir_x = f.createIfcDirection((c, s, 0.0))
    axis = f.createIfcAxis2Placement3D(pt, dir_z, dir_x)
    return f.createIfcLocalPlacement(None, axis)


def make_box_solid(f, context, wx, dy, hz):
    """Create extruded rectangle solid centred in X/Y on footprint, Z from 0 to hz (in mm)."""
    rect = f.createIfcRectangleProfileDef(
        "AREA", None,
        f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0)), f.createIfcDirection((1.0, 0.0))),
        float(wx), float(dy)
    )
    axis = f.createIfcAxis2Placement3D(
        f.createIfcCartesianPoint((0.0, 0.0, 0.0)),
        f.createIfcDirection((0.0, 0.0, 1.0)),
        f.createIfcDirection((1.0, 0.0, 0.0)),
    )
    solid = f.createIfcExtrudedAreaSolid(rect, axis, f.createIfcDirection((0.0, 0.0, 1.0)), float(hz))
    rep = f.createIfcShapeRepresentation(context, "Body", "SweptSolid", [solid])
    return f.createIfcProductDefinitionShape(None, None, [rep])


def add_pset(f, elem, owner_history, pset_name, props):
    pvals = []
    for k, v in props.items():
        if isinstance(v, bool):
            val = f.createIfcBoolean(v)
        elif isinstance(v, int):
            val = f.createIfcInteger(v)
        elif isinstance(v, float):
            val = f.createIfcReal(v)
        else:
            val = f.createIfcLabel(str(v))
        pvals.append(f.createIfcPropertySingleValue(k, None, val, None))
    pset = f.createIfcPropertySet(ifcopenshell.guid.new(), owner_history, pset_name, None, pvals)
    f.createIfcRelDefinesByProperties(ifcopenshell.guid.new(), owner_history, None, None, [elem], pset)


def build_model(out_path="output/model.ifc"):
    f = ifcopenshell.file(schema="IFC4")
    owner_history = None

    # Units: millimetres for length
    len_unit = f.createIfcSIUnit(None, "LENGTHUNIT", "MILLI", "METRE")
    area_unit = f.createIfcSIUnit(None, "AREAUNIT", None, "SQUARE_METRE")
    vol_unit = f.createIfcSIUnit(None, "VOLUMEUNIT", None, "CUBIC_METRE")
    unit_assign = f.createIfcUnitAssignment([len_unit, area_unit, vol_unit])

    # Geometric representation context
    origin3d = f.createIfcCartesianPoint((0.0, 0.0, 0.0))
    wcs = f.createIfcAxis2Placement3D(origin3d, f.createIfcDirection((0.0, 0.0, 1.0)), f.createIfcDirection((1.0, 0.0, 0.0)))
    context = f.createIfcGeometricRepresentationContext(None, "Model", 3, 1e-5, wcs, None)
    body_subctx = f.createIfcGeometricRepresentationSubContext("Body", "Model", None, None, None, None, context, None, "MODEL_VIEW", None)

    project = f.createIfcProject(ifcopenshell.guid.new(), owner_history, "dc_model_hall_seed005_d100", None, None, None, None, [context], unit_assign)
    site = f.createIfcSite(ifcopenshell.guid.new(), owner_history, "Data Center Site", None, None, make_placement(f, 0, 0, 0), None, None, "ELEMENT", None, None, None, None, None)
    building = f.createIfcBuilding(ifcopenshell.guid.new(), owner_history, "Data Hall", None, None, make_placement(f, 0, 0, 0), None, None, "ELEMENT", None, None, None)
    storey = f.createIfcBuildingStorey(ifcopenshell.guid.new(), owner_history, "Level 01", None, None, make_placement(f, 0, 0, 0), None, None, "ELEMENT", 0.0)

    f.createIfcRelAggregates(ifcopenshell.guid.new(), owner_history, None, None, project, [site])
    f.createIfcRelAggregates(ifcopenshell.guid.new(), owner_history, None, None, site, [building])
    f.createIfcRelAggregates(ifcopenshell.guid.new(), owner_history, None, None, building, [storey])

    contained = []

    # Placeholder slab (access floor 35 mm thick, top at Z=0 -> Z from -35 to 0)
    slab_shape = make_box_solid(f, body_subctx, 27000.0, 24000.0, 35.0)
    floor = f.createIfcSlab(ifcopenshell.guid.new(), owner_history, "Access Floor", None, "FLOOR", make_placement(f, 13500.0, 12000.0, -35.0), slab_shape, None, "FLOOR")
    contained.append(floor)

    # First-draft placeholder under-floor runs to establish valid output files before detailed extraction
    def add_seg(cls_name, name, obj_type, x1, y1, z1, x2, y2, z2, w, h, pset_name, pprops):
        dx, dy, dz = x2 - x1, y2 - y1, z2 - z1
        cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        if abs(dx) >= abs(dy) and abs(dx) >= abs(dz):
            length = max(abs(dx), 1.0)
            shape = make_box_solid(f, body_subctx, length, w, h)
            z0 = min(z1, z2) - h / 2.0
            rot = 0.0
        elif abs(dy) >= abs(dz):
            length = max(abs(dy), 1.0)
            shape = make_box_solid(f, body_subctx, w, length, h)
            z0 = min(z1, z2) - h / 2.0
            rot = 0.0
        else:
            length = max(abs(dz), 1.0)
            shape = make_box_solid(f, body_subctx, w, w, length)
            z0 = min(z1, z2)
            rot = 0.0
        creator = getattr(f, f"create{cls_name}")
        el = creator(ifcopenshell.guid.new(), owner_history, name, None, obj_type, make_placement(f, cx, cy, z0, rot), shape, None, "USERDEFINED")
        add_pset(f, el, owner_history, pset_name, pprops)
        contained.append(el)

    add_seg("IfcCableCarrierSegment", "CT-1-MAIN", "CableTray", 2000, 1000, -150, 20000, 1000, -150, 683, 127, "Pset_DCM_Pathway", {"Service": "Telecom", "Zone": "UnderFloor"})
    add_seg("IfcCableCarrierSegment", "BW-1-MAIN", "Busway", 2000, 2000, -160, 20000, 2000, -160, 128, 147, "Pset_DCM_Pathway", {"Service": "Power", "Zone": "UnderFloor"})
    add_seg("IfcPipeSegment", "CHW-1-MAIN", "ChilledWaterPipe", 2000, 3000, -450, 20000, 3000, -450, 168.3, 168.3, "Pset_DCM_Pathway", {"Service": "ChilledWater", "Zone": "UnderFloor"})

    f.createIfcRelContainedInSpatialStructure(ifcopenshell.guid.new(), owner_history, None, None, contained, storey)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    f.write(out_path)

    recon_path = os.path.join(os.path.dirname(os.path.abspath(out_path)), "reconciliation.json")
    with open(recon_path, "w") as rf:
        json.dump([{"sheet": "A-602", "note": "Clear height 2600 mm", "applied": "Draft initialization"}], rf, indent=2)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "output/model.ifc"
    build_model(out)
