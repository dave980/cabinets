"""
CabinetTools add-in for Autodesk Fusion
========================================
Adds a "Cabinets" panel to the Design workspace's Solid tab with two buttons:

    Build Cabinet    -> one dialog for every builder (cabinet_front.py): base,
                        tool chest, sink, upper, blind / L / diagonal corners,
                        and doors or drawer fronts on their own
    Export for CNC   -> ../CabinetExport/CabinetExport.py

The builder scripts can still be run on their own from Scripts and Add-Ins;
they then ask their questions one at a time as before.

The scripts are loaded fresh from disk on every click, so a `git pull` in the
repo is picked up straight away - no reinstall, no restart.

Install once: Utilities > Scripts and Add-Ins (Shift+S) > Add-Ins tab > "+" >
link this CabinetTools folder, then tick "Run on Startup" and click Run.
"""
import importlib.util
import json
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

BUILD_ID = 'CabinetToolsBuild'
BUILD_EVENT_ID = 'CabinetToolsBuildCabinet'

# (command id, button name, tooltip, script folder); folder None = the Build Cabinet dialog
BUTTONS = [
    (BUILD_ID, 'Build Cabinet',
     'One dialog for every cabinet: base, tool chest, sink, upper, corners, doors and drawer fronts', None),
    ('CabinetToolsExport', 'Export for CNC',
     'Lay the open cabinet out on sheets and write DXF files for VCarve', 'CabinetExport'),
]
OLD_IDS = ['CabinetToolsBase', 'CabinetToolsUpper', 'CabinetToolsCorner', 'CabinetToolsSink',
           'CabinetToolsChest', 'CabinetToolsDoor']          # removed buttons, cleaned up on start

_handlers = []          # keep event handlers alive
_run_event = None
_build_event = None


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


def _front():
    """cabinet_front.py, loaded fresh so a git pull is picked up."""
    spec = importlib.util.spec_from_file_location('cabinettools_front', os.path.join(HERE, 'cabinet_front.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BuildHandler(adsk.core.CustomEventHandler):
    """Runs the build after the dialog has closed, so the builder can open a new design."""

    def notify(self, args):
        try:
            _front().run_built(json.loads(args.additionalInfo))
        except Exception:
            _ui().messageBox('The build stopped with an error:\n\n' + traceback.format_exc(), 'Cabinets')


class BuildDialogHandler(adsk.core.CommandCreatedEventHandler):
    def notify(self, args):
        try:
            front = _front()
            front.attach(args.command,
                         lambda v: adsk.core.Application.get().fireCustomEvent(BUILD_EVENT_ID, json.dumps(v)),
                         _handlers)
        except Exception:
            _ui().messageBox('The Build Cabinet dialog failed:\n\n' + traceback.format_exc(), 'Cabinets')


class ButtonCreatedHandler(adsk.core.CommandCreatedEventHandler):
    def __init__(self, folder):
        super().__init__()
        self.folder = folder

    def notify(self, args):
        # no dialog of our own: hand off to the custom event and let the command end
        adsk.core.Application.get().fireCustomEvent(RUN_EVENT_ID, self.folder)


def _icon_folder(folder):
    res = os.path.join(HERE, 'resources', folder or 'BaseCabinetBuilder')
    return res if os.path.isdir(res) else ''


def run(_context):
    global _run_event, _build_event
    try:
        app = adsk.core.Application.get()
        ui = app.userInterface
        _cleanup(ui)

        _run_event = app.registerCustomEvent(RUN_EVENT_ID)
        h = RunScriptHandler()
        _run_event.add(h)
        _handlers.append(h)
        _build_event = app.registerCustomEvent(BUILD_EVENT_ID)
        h = BuildHandler()
        _build_event.add(h)
        _handlers.append(h)

        tab = ui.workspaces.itemById(WORKSPACE_ID).toolbarTabs.itemById(TAB_ID)
        panel = tab.toolbarPanels.itemById(PANEL_ID) or tab.toolbarPanels.add(PANEL_ID, PANEL_NAME)
        for cmd_id, name, tip, folder in BUTTONS:
            cmd_def = ui.commandDefinitions.addButtonDefinition(cmd_id, name, tip, _icon_folder(folder))
            ch = ButtonCreatedHandler(folder) if folder else BuildDialogHandler()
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
    for cmd_id in [b[0] for b in BUTTONS] + OLD_IDS:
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
    app.unregisterCustomEvent(BUILD_EVENT_ID)


def stop(_context):
    try:
        _cleanup(_ui())
        _handlers.clear()
    except Exception:
        _ui().messageBox('CabinetTools failed to stop:\n\n' + traceback.format_exc(), 'Cabinets')
