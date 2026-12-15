"""
A small stand-in for the parts of the Autodesk Fusion API that the cabinet
scripts use, so the same builder code runs without Fusion.

It does not model solids. Each body is recorded as a base prism (a rectangle,
polygon or circle sketched on a principal plane and extruded) plus the list of
prisms and cones cut from it. Standalone/flatten.py turns that record into the
flat parts the CNC export lays out on sheets.

Units are centimetres, like Fusion's internal units.
"""
from . import core, fusion  # noqa: F401
