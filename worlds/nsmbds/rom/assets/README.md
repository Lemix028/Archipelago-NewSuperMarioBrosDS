# Archipelago menu footer

`archipelago_footer.png` is the transparent, DS-resolution source artwork.
`archipelago_footer.bin` contains its 128 x 16 row-major palette indices
(one byte per pixel, transparency at index zero). The ROM patcher needs no
image library and retains the retail title palette and sprite geometry.

The lettering is rendered directly from **New Super Mario Font U** by
Michael B., using `tools/build_title_logo.py`. The font file and its source
attribution are included in `tools/fonts/`.

Text settings:

- Text: `ARCHIPELAGO`
- Font size: 16 pixels, rasterized directly at DS resolution. The slightly
  smaller glyphs leave room for the heavier outline in the native sprite.
- Fill: white, with a two-pixel black outline matching the original footer's
  stronger black border.
- Canvas: 128 x 16 pixels, centered at the original footer position.
- Glyphs retain their original proportions; no image resizing is used.

To rebuild from the bundled font, run from the Core checkout:

```powershell
python -m worlds.nsmbds.tools.build_title_logo
```

The patch changes only bytes 0x2B80..0x307F of NitroFS file 2085 after
decompression: the five 32 x 16 sprite pieces containing ©2006 Nintendo.
The replacement is centered at the same screen position. The large original
New Super Mario Bros. logo, secondary logo asset, animation copies, TM,
palettes, OAM tables, and game code are preserved.
