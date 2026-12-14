"""
CabinetTools add-in for Autodesk Fusion
========================================
Adds a "Cabinets" panel to the Design workspace's Solid tab with buttons that run the scripts in this repo:

    Base Cabinet            -> ../BaseCabinetBuilder/BaseCabinetBuilder.py
    Upper Cabinet           -> ../UpperCabinetBuilder/UpperCabinetBuilder.py
    Corner Cabinet          -> ../CornerCabinetBuilder/CornerCabinetBuilder.py
    Sink Cabinet            -> ../SinkCabinetBuilder/SinkCabinetBuilder.py
    Tool Chest              -> ../ToolChestBuilder/ToolChestBuilder.py
    Door / Drawer Front     -> ../DoorBuilder/DoorBuilder.py
    Export for CNC          -> ../CabinetExport/CabinetExport.py

The scripts are loaded fresh from disk on every click, so a `git pull` in the
repo is picked up straight away - no reinstall, no restart.

Install once: Utilities > Scripts and Add-Ins (Shift+S) > Add-Ins tab > "+" >
link this CabinetTools folder, then tick "Run on Startup" and click Run.
"""
import importlib.util
import os
import traceback

import adsk.core

PANEL_ID = 'CabinetToolsPanel'
PANEL_NAME = 'Cabinets'
TAB_ID = 'SolidTab'                       # Design workspace > Solid tab
WORKSPACE_ID = 'FusionSolidEnvironment'
RUN_EVENT_ID = 'CabinetToolsRunScript'

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

# (command id, button name, tooltip, script folder)
BUTTONS = [
    ('CabinetToolsBase', 'Base Cabinet',
     'Build a base cabinet: any mix of drawers and door sections', 'BaseCabinetBuilder'),
    ('CabinetToolsUpper', 'Upper Cabinet',
     'Build an upper (wall) cabinet with doors and shelves', 'UpperCabinetBuilder'),
    ('CabinetToolsCorner', 'Corner Cabinet',
     'Build a blind corner cabinet, base or upper', 'CornerCabinetBuilder'),
    ('CabinetToolsSink', 'Sink Cabinet',
     'Build a sink base: false front over doors, open back, no shelf', 'SinkCabinetBuilder'),
    ('CabinetToolsChest', 'Tool Chest',
     'Build a tool chest base: graduated drawers, standard or heavy-duty slides', 'ToolChestBuilder'),
    ('CabinetToolsDoor', 'Door / Drawer Front',
     'Build slab, shaker or CNC-recessed doors and drawer fronts', 'DoorBuilder'),
    ('CabinetToolsExport', 'Export for CNC',
     'Lay the open cabinet out on sheets and write DXF files for VCarve', 'CabinetExport'),
]

_handlers = []          # keep event handlers alive
_run_event = None


def _ui():
    return adsk.core.Application.get().userInterface


def _run_script(folder):
    """Load the script fresh from disk and call its run()."""
    path = os.path.join(REPO, folder, folder + '.py')
    if not os.path.isfile(path):
        _ui().messageBox(f'Cannot find {path}\n\nThe CabinetTools folder must stay inside the cabinets repo, '
                         'next to the script folders.', 'Cabinets')
        return
    spec = importlib.util.spec_from_file_location(f'cabinettools_{folder}', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.run('')


class RunScriptHandler(adsk.core.CustomEventHandler):
    """Runs the script outside the button's command, so the script is free
    to create a new design and show its own prompts."""

    def notify(self, args):
        try:
            _run_script(args.additionalInfo)
        except Exception:
            _ui().messageBox('The script stopped with an error:\n\n' + traceback.format_exc(), 'Cabinets')


class ButtonCreatedHandler(adsk.core.CommandCreatedEventHandler):
    def __init__(self, folder):
        super().__init__()
        self.folder = folder

    def notify(self, args):
        # no dialog of our own: hand off to the custom event and let the command end
        adsk.core.Application.get().fireCustomEvent(RUN_EVENT_ID, self.folder)


def _icon_folder(folder):
    res = os.path.join(HERE, 'resources', folder)
    return res if os.path.isdir(res) else ''


def run(_context):
    global _run_event
    try:
        app = adsk.core.Application.get()
        ui = app.userInterface
        _cleanup(ui)

        _run_event = app.registerCustomEvent(RUN_EVENT_ID)
        h = RunScriptHandler()
        _run_event.add(h)
        _handlers.append(h)

        tab = ui.workspaces.itemById(WORKSPACE_ID).toolbarTabs.itemById(TAB_ID)
        panel = tab.toolbarPanels.itemById(PANEL_ID) or tab.toolbarPanels.add(PANEL_ID, PANEL_NAME)
        for cmd_id, name, tip, folder in BUTTONS:
            cmd_def = ui.commandDefinitions.addButtonDefinition(cmd_id, name, tip, _icon_folder(folder))
            ch = ButtonCreatedHandler(folder)
            cmd_def.commandCreated.add(ch)
            _handlers.append(ch)
            ctrl = panel.controls.addCommand(cmd_def)
            ctrl.isPromotedByDefault = True
            ctrl.isPromoted = True
    except Exception:
        _ui().messageBox('CabinetTools failed to start:\n\n' + traceback.format_exc(), 'Cabinets')


def _cleanup(ui):
    ws = ui.workspaces.itemById(WORKSPACE_ID)
    tab = ws.toolbarTabs.itemById(TAB_ID) if ws else None
    panel = tab.toolbarPanels.itemById(PANEL_ID) if tab else None
    for cmd_id, _, _, _ in BUTTONS:
        if panel:
            ctrl = panel.controls.itemById(cmd_id)
            if ctrl:
                ctrl.deleteMe()
        cmd_def = ui.commandDefinitions.itemById(cmd_id)
        if cmd_def:
            cmd_def.deleteMe()
    if panel:
        panel.deleteMe()
    app = adsk.core.Application.get()
    app.unregisterCustomEvent(RUN_EVENT_ID)


def stop(_context):
    try:
        _cleanup(_ui())
        _handlers.clear()
    except Exception:
        _ui().messageBox('CabinetTools failed to stop:\n\n' + traceback.format_exc(), 'Cabinets')
