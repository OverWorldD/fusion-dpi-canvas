# DpiCanvas - insert scanned image as canvas at true physical size from DPI.
# Fusion's Insert > Canvas ignores DPI metadata and scales to fit the plane.
# This add-in reads DPI (PNG pHYs / JPEG JFIF+EXIF / TIFF tags, stdlib only)
# and sets the canvas transform matrix to pixels/DPI*25.4 mm.
# Fusion API internal units are centimetres, so matrix vectors are in cm.
import os
import sys
import traceback

import adsk.core
import adsk.fusion

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from image_dpi import read_image_info, physical_mm  # noqa: E402

app = adsk.core.Application.get()
ui = app.userInterface if app else None

CMD_ID = "DpiCanvasInsert"
CMD_NAME = "Canvas with DPI (scanned image)"
_handlers = []


class CommandCreatedHandler(adsk.core.CommandCreatedEventHandler):
    def notify(self, args):
        try:
            cmd = args.command
            inputs = cmd.commandInputs

            plane = inputs.addSelectionInput(
                "plane", "Plane / face",
                "Select a planar face or construction plane. Leave empty for the XY plane.")
            plane.addSelectionFilter("PlanarFaces")
            plane.addSelectionFilter("ConstructionPlanes")
            plane.setSelectionLimits(0, 1)

            inputs.addBoolValueInput("center", "Center on origin / face center",
                                     True, "", True)
            scale = inputs.addFloatSpinnerCommandInput(
                "scalePct", "Scale % (100 = true size)", "",
                1.0, 1000.0, 1.0, 100.0)
            scale.tooltip = "100% gives the size from the image DPI."

            on_execute = CommandExecuteHandler()
            cmd.execute.add(on_execute)
            _handlers.append(on_execute)
        except Exception:
            if ui:
                ui.messageBox("DpiCanvas error:\n" + traceback.format_exc())


class CommandExecuteHandler(adsk.core.CommandEventHandler):
    def notify(self, args):
        try:
            inputs = args.command.commandInputs
            plane_input = inputs.itemById("plane")
            center = inputs.itemById("center").value
            scale_pct = inputs.itemById("scalePct").value

            design = adsk.fusion.Design.cast(app.activeProduct)
            if not design:
                ui.messageBox("Open a design first.")
                return
            root = design.rootComponent

            # 1. Pick image file
            dlg = ui.createFileDialog()
            dlg.title = "Select scanned image (PNG, JPG, TIF)"
            dlg.filter = "Images (*.png;*.jpg;*.jpeg;*.tif;*.tiff;*.bmp)"
            dlg.isMultiSelectEnabled = False
            if dlg.showOpen() != adsk.core.DialogResults.DialogOK:
                return
            path = dlg.filename

            # 2. Read pixels + DPI, stdlib only
            info = read_image_info(path)
            if not info["dpi_x"]:
                val, ok = ui.inputBox(
                    "%s %dx%d px has no DPI in the file.\n"
                    "Enter the scanner DPI (e.g. 300):" % (
                        info["format"], info["width_px"], info["height_px"]),
                    "DPI missing", "300")
                if not ok:
                    return
                dpi = float(val.replace(",", "."))
                if dpi <= 0:
                    ui.messageBox("DPI must be greater than 0.")
                    return
                info["dpi_x"] = info["dpi_y"] = dpi
                info["source"] = "manually entered"

            width_mm, height_mm = physical_mm(info)
            width_mm *= scale_pct / 100.0
            height_mm *= scale_pct / 100.0

            # 3. Target plane: selected, else XY base plane
            if plane_input.selectionCount > 0:
                entity = plane_input.selection(0).entity
            else:
                entity = root.xYConstructionPlane

            # Origin in the plane's 2D parametric space.
            # Construction planes: origin (0,0). Planar faces: parametric
            # centre is the canvas origin (per Autodesk canvas docs).
            origin_x = origin_y = 0.0
            if isinstance(entity, adsk.fusion.BRepFace):
                bounds = entity.evaluator.parametricRange()
                origin_x = (bounds.minPoint.x + bounds.maxPoint.x) / 2.0
                origin_y = (bounds.minPoint.y + bounds.maxPoint.y) / 2.0
                if entity.isParamReversed:
                    # X runs opposite in parametric space; flip via matrix.
                    pass

            # Matrix vectors are in cm (Fusion API internal unit).
            # Canvas coordinate origin is its lower-left corner, so
            # centring means offsetting by -w/2, -h/2.
            w_cm, h_cm = width_mm / 10.0, height_mm / 10.0
            if center:
                origin_x -= w_cm / 2.0
                origin_y -= h_cm / 2.0

            x_vec = adsk.core.Vector2D.create(w_cm, 0)
            if isinstance(entity, adsk.fusion.BRepFace) and entity.isParamReversed:
                x_vec = adsk.core.Vector2D.create(-w_cm, 0)
                if center:
                    origin_x += w_cm  # compensate flip so it stays centred
            y_vec = adsk.core.Vector2D.create(0, h_cm)
            matrix = adsk.core.Matrix2D.create()
            matrix.setWithCoordinateSystem(
                adsk.core.Point2D.create(origin_x, origin_y), x_vec, y_vec)

            canvas_input = root.canvases.createInput(path, entity)
            canvas_input.transform = matrix
            canvas = root.canvases.add(canvas_input)
            try:
                canvas.name = "%s (%.0f dpi)" % (
                    os.path.splitext(os.path.basename(path))[0],
                    info["dpi_x"])
            except Exception:
                pass

            ui.messageBox(
                "Canvas inserted at true size:\n"
                "%s, %d x %d px, %.1f x %.1f dpi (%s)\n"
                "Size: %.2f x %.2f mm%s" % (
                    info["format"], info["width_px"], info["height_px"],
                    info["dpi_x"], info["dpi_y"], info["source"],
                    width_mm, height_mm,
                    "" if scale_pct == 100 else " (scale %.0f %%)" % scale_pct))
        except Exception:
            if ui:
                ui.messageBox("DpiCanvas error:\n" + traceback.format_exc())


def run(context):
    try:
        cmd_defs = ui.commandDefinitions
        existing = cmd_defs.itemById(CMD_ID)
        if existing:
            existing.deleteMe()
        resource_folder = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "resources")
        cmd_def = cmd_defs.addButtonDefinition(
            CMD_ID, CMD_NAME,
            "Insert a scanned image as a canvas at true size from DPI",
            resource_folder)
        handler = CommandCreatedHandler()
        cmd_def.commandCreated.add(handler)
        _handlers.append(handler)

        # Button in Insert panel. Correct ID is InsertPanel (not
        # SolidInsertPanel). Fallbacks if Fusion renames panels.
        workspace = ui.workspaces.itemById("FusionSolidEnvironment")
        panel = None
        tried = []
        if workspace:
            for pid in ("InsertPanel", "SolidInsertPanel",
                        "SolidScriptsAddinsPanel", "SolidCreatePanel"):
                tried.append(pid)
                panel = workspace.toolbarPanels.itemById(pid)
                if panel:
                    break
        if panel:
            existing_ctrl = panel.controls.itemById(CMD_ID)
            if existing_ctrl:
                existing_ctrl.deleteMe()
            control = panel.controls.addCommand(cmd_def)
            control.isPromotedByDefault = True
            control.isPromoted = True
        else:
            ui.messageBox("DpiCanvas: found no panel. Tried: "
                          + ", ".join(tried))
    except Exception:
        if ui:
            ui.messageBox("DpiCanvas startup error:\n" + traceback.format_exc())


def stop(context):
    try:
        workspace = ui.workspaces.itemById("FusionSolidEnvironment")
        if workspace:
            for pid in ("InsertPanel", "SolidInsertPanel",
                        "SolidScriptsAddinsPanel", "SolidCreatePanel"):
                panel = workspace.toolbarPanels.itemById(pid)
                if panel:
                    control = panel.controls.itemById(CMD_ID)
                    if control:
                        control.deleteMe()
        cmd_def = ui.commandDefinitions.itemById(CMD_ID)
        if cmd_def:
            cmd_def.deleteMe()
    except Exception:
        pass
    _handlers.clear()
