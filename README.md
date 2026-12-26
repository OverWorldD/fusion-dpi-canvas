# DpiCanvas for Fusion

Version 1.1.0

Author: ThingWizard

Inserts a scanned image as a canvas at true physical size, based on the
image DPI metadata. Fusion's own Insert, Canvas ignores DPI and scales
the image to fit the plane, so an A4 scan does not become 210 x 297 mm.
This add-in reads DPI from the file and sets the canvas transform matrix
to pixels / DPI x 25.4 mm.

Supported formats: PNG (pHYs), JPEG (JFIF and EXIF, EXIF wins), TIFF
(tags 282/283/296), BMP (ppm). Python standard library only, no Pillow
needed in Fusion's Python. If the file has no DPI, the add-in asks for
the scanner DPI.

## Example

![Scanned part inserted at true size in Fusion](image.png)

A scanned part with a ruler beside it, inserted with DpiCanvas. The
50 mm span on the ruler measures 50.007 mm in Fusion, so the canvas
lands at true physical size from the scan DPI.

## Installation on Windows

1. Copy the whole `DpiCanvas` folder, including the `resources`
   subfolder with the button icons, to:
   `%appdata%\Autodesk\Autodesk Fusion\API\AddIns\`
   Older installations use instead:
   `%appdata%\Autodesk\Autodesk Fusion 360\API\AddIns\`
   Not sure which: open Fusion, Utilities, Scripts and Add-Ins, and check
   the path of an existing add-in, or use the plus menu there and choose
   "Script or add-in from device" and point to `DpiCanvas.py`.
2. Restart Fusion, or open Scripts and Add-Ins (Shift+S), Add-Ins tab,
   select DpiCanvas and click Run. Tick Run on Startup if the button
   should be there every time.
3. The button "Canvas with DPI (scanned image)" appears in the Insert
   panel in the Design workspace.

Folder name, .py file and .manifest file must all be named DpiCanvas.

## Usage

1. Open the design, click the button in the Insert panel.
2. Optionally select a planar face or construction plane. Leave empty
   for the XY plane. Centering and scale percent can be adjusted,
   100 percent is true size from DPI.
3. Click OK and select the image file. The canvas is inserted and a box
   shows pixels, DPI, source and size in mm. Check against a known
   dimension the first time, for example with Measure.

## Limitations

- DPI in the file must match the scan. Many programs write 72 or 96 dpi
  as a placeholder, then the size is wrong by that factor. EXIF is
  preferred over JFIF for that reason, but check the first insertion.
- Canvas, not Decal. The image lies on a plane or a planar face.
- On planar faces the face parametric center is used as origin. Mirrored
  faces (isParamReversed) are flipped in X, but try it on your face,
  orientation may need Flip in Edit Canvas afterwards.
- Centering assumes the canvas matrix origin is the lower-left corner,
  per Autodesk canvas documentation and its DPI example. If the image
  is offset by half its width, turn centering off.
- API calls follow Autodesk documentation "Understanding Canvases in
  Fusion": root.canvases.createInput(file, plane), transform with
  Matrix2D where vectors are in cm, root.canvases.add.
- If the add-in does not show in the list: try changing
  "autodeskProduct" in DpiCanvas.manifest from "Fusion360" to "Fusion",
  newer Fusion uses that name.

## Files

- DpiCanvas/DpiCanvas.py, the add-in, button, dialog, canvas insertion
- DpiCanvas/image_dpi.py, DPI parsing, standard library only
- DpiCanvas/DpiCanvas.manifest
- DpiCanvas/resources/16x16.png, 32x32.png, 64x64.png, button icons
- tests/test_image_dpi.py, generates sample images and verifies parsing
