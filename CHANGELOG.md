# Changelog

## 1.2.2

- Comment cleanup, no functional change.

## 1.2.1

- Plane-aware orientation: canvas orientation is corrected per plane
  automatically, XY top/bottom, XZ front/back and YZ left/right, so
  the image reads correctly on all planes with the flip boxes
  unchecked. Verified on all planes.
- Flip horizontal / Flip vertical checkboxes kept for manual
  correction, for example a scan made face down.
- Live preview in the dialog, image chosen with Select image.

## 1.2.0

- Live preview: image is chosen inside the dialog with the
  Select image button, dialog shows filename, pixels and DPI, and
  the canvas preview updates live while plane, centering, scale and
  flip toggles change. OK inserts once, Cancel discards the preview.
- Flip horizontal / Flip vertical toggles added.

## 1.1.0

- Button icon, Fusion canvas style with DPI written on it, in
  DpiCanvas/resources (16x16, 32x32, 64x64).
- Author set to ThingWizard, version shown in the Fusion dialog
  title and tooltip.
- Orientation fix for mirrored canvas insertion.

## 1.0.0

- First release. Insert a scanned image as a canvas at true physical
  size using DPI metadata, which Fusion's own Canvas command ignores.
- DPI read from PNG pHYs, JPEG JFIF/EXIF, TIFF and BMP with Python
  standard library only. Asks for scanner DPI if the file has none.
- Plane / face selection, centering and scale percent.
