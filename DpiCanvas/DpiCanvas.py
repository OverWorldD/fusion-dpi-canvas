# DpiCanvas - insert scanned image as canvas at true physical size from DPI.
# Author: ThingWizard
# Version: 1.2.1
# Fusion's Insert > Canvas ignores DPI metadata and scales to fit the plane.
# This add-in reads DPI (PNG pHYs / JPEG JFIF+EXIF / TIFF tags, stdlib only)
# and sets the canvas transform matrix to pixels/DPI*25.4 mm.
# Fusion API internal units are centimetres, so matrix vectors are in cm.
#
# Preview: the image is chosen inside the dialog (Select image button),
# so executePreview can create the canvas temporarily and Fusion shows it
# live while Scale / Center / Plane change. The preview result is
# NOT marked valid, so pressing OK still runs execute and creates the
# real canvas once. Cancel discards the preview.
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
CMD_NAME = "Canvas with DPI (scanned image) v1.2.1"
_handlers = []

# Currently chosen image, shared by inputChanged / preview / execute.
_state = {"path": None, "info": None, "picking": False}


def _pick_image():
    """File dialog + DPI read. Returns True if an image was chosen."""
    dlg = ui.createFileDialog()
    dlg.title = "Select scanned image (PNG, JPG, TIF)"
    dlg.filter = "Images (*.png;*.jpg;*.jpeg;*.tif;*.tiff;*.bmp)"
    dlg.isMultiSelectEnabled = False
    if dlg.showOpen() != adsk.core.DialogResults.DialogOK:
        return False
    path = dlg.filename
    info = read_image_info(path)
    if not info["dpi_x"]:
        val, ok = ui.inputBox(
            "%s %dx%d px has no DPI in the file.\n"
            "Enter the scanner DPI (e.g. 300):" % (
                info["format"], info["width_px"], info["height_px"]),
            "DPI missing", "300")
        if not ok:
            return False
        dpi = float(val.replace(",", "."))
        if dpi <= 0:
            ui.messageBox("DPI must be greater than 0.")
            return False
        info["dpi_x"] = info["dpi_y"] = dpi
        info["source"] = "manually entered"
    _state["path"] = path
    _state["info"] = info
    return True


def _plane_correction(entity, root):
    """Return (negate_x, negate_y) for entity plane normal axis."""
    # Direct construction-plane identity first.
    try:
        token = entity.entityToken
        if token == root.xYConstructionPlane.entityToken:
            return (False, False)   # XY top/bottom
        if token in (root.xZConstructionPlane.entityToken,
                     root.yZConstructionPlane.entityToken):
            return (True, False)    # XZ front/back, YZ left/right
    except Exception:
        pass
    # Otherwise classify by geometry normal dominant axis.
    normal = None
    try:
        geom = entity.geometry
        normal = geom.normal
    except Exception:
        normal = None
    if normal is None:
        try:
            # BRepFace evaluator fallback.
            ok, n = entity.evaluator.getNormalAtPoint(
                entity.pointOnFace)
            if ok:
                normal = n
        except Exception:
            normal = None
    if normal is not None:
        ax, ay, az = abs(normal.x), abs(normal.y), abs(normal.z)
        if az >= ax and az >= ay:
            return (False, False)   # XY
        return (True, False)        # XZ or YZ
    return (True, False)            # fallback base


def _insert_canvas(inputs):
    """Create the canvas from current dialog inputs + chosen image.

    Used by both executePreview (temporary) and execute (real).
    Returns (info, width_mm, height_mm, scale_pct) or None if no image.
    """
    if not _state["path"] or not _state["info"]:
        return None
    path = _state["path"]
    info = _state["info"]

    plane_input = inputs.itemById("plane")
    center = inputs.itemById("center").value
    scale_pct = inputs.itemById("scalePct").value
    flip_h_input = inputs.itemById("flipHorizontal")
    flip_v_input = inputs.itemById("flipVertical")
    flip_h = flip_h_input.value if flip_h_input else False
    flip_v = flip_v_input.value if flip_v_input else False

    design = adsk.fusion.Design.cast(app.activeProduct)
    if not design:
        return None
    root = design.rootComponent

    width_mm, height_mm = physical_mm(info)
    width_mm *= scale_pct / 100.0
    height_mm *= scale_pct / 100.0

    # Target plane: selected, else XY base plane
    if plane_input.selectionCount > 0:
        entity = plane_input.selection(0).entity
    else:
        entity = root.xYConstructionPlane

    # Target centre in the plane's 2D parametric space.
    # Construction planes: origin (0,0). Planar faces: parametric
    # centre (per Autodesk canvas docs).
    target_x = target_y = 0.0
    if isinstance(entity, adsk.fusion.BRepFace):
        bounds = entity.evaluator.parametricRange()
        target_x = (bounds.minPoint.x + bounds.maxPoint.x) / 2.0
        target_y = (bounds.minPoint.y + bounds.maxPoint.y) / 2.0

    # Matrix vectors are in cm (Fusion API internal unit).
    w_cm, h_cm = width_mm / 10.0, height_mm / 10.0

    canvas_input = root.canvases.createInput(path, entity)

    # Read Fusion's default axis directions and rescale them
    # to the true DPI size.
    #
    # Plane-aware orientation correction (boxes unticked):
    # Joachim tested 2026-12-26 with previous default
    # both-axes-negated: left/front planes needed Flip
    # vertical checked to read correctly, top/bottom needed
    # Flip horizontal in addition. Hence correction table:
    #   plane normal | meaning      | negate X | negate Y
    #   Z            | XY top/bottom|  False   |  False
    #   Y            | XZ front/back|  True    |  False
    #   X            | YZ left/right|  True    |  False
    #   unknown/face | fallback     |  True    |  False
    # i.e. XZ/YZ base is X-only negation; XY is no negation
    # (both toggles relative to old both-negated default).
    # Flip checkboxes flip additionally on their axis.
    # Adjust this table only if a plane reads wrong.
    def_origin, def_x, def_y = \
        canvas_input.transform.getAsCoordinateSystem()
    if def_x.length > 0 and def_y.length > 0:
        x_vec = adsk.core.Vector2D.create(
            def_x.x / def_x.length * w_cm,
            def_x.y / def_x.length * w_cm)
        y_vec = adsk.core.Vector2D.create(
            def_y.x / def_y.length * h_cm,
            def_y.y / def_y.length * h_cm)
    else:
        x_vec = adsk.core.Vector2D.create(w_cm, 0)
        y_vec = adsk.core.Vector2D.create(0, h_cm)
    # Plane-aware correction, then manual flip boxes.
    # Centring below uses x_vec + y_vec, so offset adjusts.
    negate_x, negate_y = _plane_correction(entity, root)
    if negate_x ^ flip_h:
        x_vec = adsk.core.Vector2D.create(-x_vec.x, -x_vec.y)
    if negate_y ^ flip_v:
        y_vec = adsk.core.Vector2D.create(-y_vec.x, -y_vec.y)

    # Canvas spans origin .. origin+x_vec+y_vec. Centre it on
    # the target, or put its bounding-box lower-left corner
    # at the target when centring is off.
    if center:
        origin_x = target_x - (x_vec.x + y_vec.x) / 2.0
        origin_y = target_y - (x_vec.y + y_vec.y) / 2.0
    else:
        origin_x = target_x - min(0.0, x_vec.x + y_vec.x,
                                  x_vec.x, y_vec.x)
        origin_y = target_y - min(0.0, x_vec.y + y_vec.y,
                                  x_vec.y, y_vec.y)

    matrix = adsk.core.Matrix2D.create()
    matrix.setWithCoordinateSystem(
        adsk.core.Point2D.create(origin_x, origin_y), x_vec, y_vec)
    canvas_input.transform = matrix
    canvas = root.canvases.add(canvas_input)
    try:
        canvas.name = "%s (%.0f dpi)" % (
            os.path.splitext(os.path.basename(path))[0],
            info["dpi_x"])
    except Exception:
        pass
    return info, width_mm, height_mm, scale_pct


class CommandCreatedHandler(adsk.core.CommandCreatedEventHandler):
    def notify(self, args):
        try:
            _state["path"] = None
            _state["info"] = None
            cmd = args.command
            inputs = cmd.commandInputs

            # Image first, so preview has something to show.
            inputs.addBoolValueInput("selectImage", "Select image...",
                                     False, "", False)
            path_input = inputs.addStringValueInput(
                "imagePath", "Image", "(none selected)")
            path_input.isReadOnly = True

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
            inputs.addBoolValueInput("flipHorizontal", "Flip horizontal",
                                     True, "", False)
            inputs.addBoolValueInput("flipVertical", "Flip vertical",
                                     True, "", False)

            for handler, event in (
                    (InputChangedHandler(), cmd.inputChanged),
                    (ValidateInputsHandler(), cmd.validateInputs),
                    (ExecutePreviewHandler(), cmd.executePreview),
                    (CommandExecuteHandler(), cmd.execute)):
                event.add(handler)
                _handlers.append(handler)
        except Exception:
            if ui:
                ui.messageBox("DpiCanvas error:\n" + traceback.format_exc())


class InputChangedHandler(adsk.core.InputChangedEventHandler):
    def notify(self, args):
        try:
            if args.input.id != "selectImage" or _state["picking"]:
                return
            _state["picking"] = True
            try:
                if _pick_image():
                    path_input = args.inputs.itemById("imagePath")
                    if path_input:
                        info = _state["info"]
                        path_input.value = "%s (%d x %d px, %.0f dpi)" % (
                            os.path.basename(_state["path"]),
                            info["width_px"], info["height_px"],
                            info["dpi_x"])
            finally:
                _state["picking"] = False
                # Un-press the button so it can be clicked again.
                try:
                    args.input.value = False
                except Exception:
                    pass
            # Refresh preview + OK-button validation.
            try:
                args.command.doExecutePreview()
            except Exception:
                pass
        except Exception:
            if ui:
                ui.messageBox("DpiCanvas error:\n" + traceback.format_exc())


class ValidateInputsHandler(adsk.core.ValidateInputsEventHandler):
    def notify(self, args):
        # OK only once an image is chosen.
        args.areInputsValid = bool(_state["path"])


class ExecutePreviewHandler(adsk.core.CommandEventHandler):
    def notify(self, args):
        try:
            # Temporary canvas; Fusion discards it when inputs
            # change, on Cancel, and before execute runs.
            # Do NOT set args.isValidResult: that would make the
            # preview the final result and skip execute.
            _insert_canvas(args.command.commandInputs)
        except Exception:
            # Never pop a dialog from preview; it fires on every
            # input change. Execute will surface real errors.
            pass


class CommandExecuteHandler(adsk.core.CommandEventHandler):
    def notify(self, args):
        try:
            design = adsk.fusion.Design.cast(app.activeProduct)
            if not design:
                ui.messageBox("Open a design first.")
                return
            if not _state["path"]:
                # Fallback if validation let OK through without image.
                if not _pick_image():
                    return
            result = _insert_canvas(args.command.commandInputs)
            if not result:
                ui.messageBox("No image selected.")
                return
            info, width_mm, height_mm, scale_pct = result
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
            "Insert a scanned image as a canvas at true size from DPI. DpiCanvas v1.2.1 by ThingWizard",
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
