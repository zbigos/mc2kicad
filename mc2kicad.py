#!/usr/bin/env python3
"""Turn Minecraft text and pixel art into polygons you can paste into KiCad.

examples:
  mc2kicad.py text "Creeper Inside" --height 1.5 -o label.txt
  mc2kicad.py text "Creeper Inside" --font enchanting --height 1.5 -o label.txt
  mc2kicad.py grid examples/gem.txt --px 0.5 --map "#=F.SilkS" --map "Y=F.Cu+F.Mask"
"""

import argparse
import sys
import urllib.request
import uuid
from pathlib import Path

import numpy as np
from PIL import Image
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

ATLAS_URL = (
    "https://raw.githubusercontent.com/InventivetalentDev/minecraft-assets/"
    "1.20.4/assets/minecraft/textures/font/"
)
CACHE_DIR = Path.home() / ".cache" / "mc2kicad"
FONTS = {
    "default": "ascii.png",
    "enchanting": "ascii_sga.png",  # Standard Galactic Alphabet, letters only
}

GLYPH_SIZE = 8  # atlas cell size, in font pixels
CAP_HEIGHT = 7  # height of a capital letter, in font pixels
SPACE_WIDTH = 4  # advance of a space, in font pixels

LAYERS = [
    (0, "F.Cu", "signal"),
    (4, "In1.Cu", "signal"),
    (6, "In2.Cu", "signal"),
    (8, "In3.Cu", "signal"),
    (10, "In4.Cu", "signal"),
    (12, "In5.Cu", "signal"),
    (14, "In6.Cu", "signal"),
    (16, "In7.Cu", "signal"),
    (18, "In8.Cu", "signal"),
    (2, "B.Cu", "signal"),
    (9, "F.Adhes", 'user "F.Adhesive"'),
    (11, "B.Adhes", 'user "B.Adhesive"'),
    (13, "F.Paste", "user"),
    (15, "B.Paste", "user"),
    (5, "F.SilkS", 'user "F.Silkscreen"'),
    (7, "B.SilkS", 'user "B.Silkscreen"'),
    (1, "F.Mask", "user"),
    (3, "B.Mask", "user"),
    (17, "Dwgs.User", 'user "User.Drawings"'),
    (19, "Cmts.User", 'user "User.Comments"'),
    (21, "Eco1.User", 'user "User.Eco1"'),
    (23, "Eco2.User", 'user "User.Eco2"'),
    (25, "Edge.Cuts", "user"),
    (27, "Margin", "user"),
    (31, "F.CrtYd", 'user "F.Courtyard"'),
    (29, "B.CrtYd", 'user "B.Courtyard"'),
    (35, "F.Fab", "user"),
    (33, "B.Fab", "user"),
    (39, "User.1", "user"),
    (41, "User.2", "user"),
    (43, "User.3", "user"),
    (45, "User.4", "user"),
]
LAYER_NAMES = {name for _, name, _ in LAYERS}


# --- input: text or ASCII art -> sets of (column, row) cells ---


def load_atlas(font):
    """Return the font atlas as a boolean array, downloading it on first use."""
    path = CACHE_DIR / FONTS[font]
    if not path.exists():
        with urllib.request.urlopen(ATLAS_URL + FONTS[font], timeout=30) as response:
            data = response.read()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return np.array(Image.open(path).convert("RGBA"))[:, :, 3] > 128


def text_cells(text, font):
    """Return one set of cells per visible character."""
    atlas = load_atlas(font)
    letters = []
    x = 0
    for char in text:
        if char == " ":
            x += SPACE_WIDTH
            continue
        # Only printable ASCII sits at its own code point in the atlas.
        glyph = None
        if "!" <= char <= "~":
            row, col = (i * GLYPH_SIZE for i in divmod(ord(char), 16))
            glyph = atlas[row : row + GLYPH_SIZE, col : col + GLYPH_SIZE]
        if glyph is None or not glyph.any():
            raise ValueError(f"the {font} font has no glyph for {char!r}")
        rows, cols = np.nonzero(glyph)
        letters.append({(x + int(c), int(r)) for r, c in zip(rows, cols)})
        x += int(cols.max()) + 2  # glyph width plus one pixel of spacing
    return letters


def grid_cells(path, char):
    """Return the cells of an ASCII art file that contain `char`."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return {
        (col, row)
        for row, line in enumerate(lines)
        for col, cell in enumerate(line)
        if cell == char
    }


# --- geometry: cells -> hole-free outlines ---


def split_holes(shape):
    """Split a shape into polygons without holes, since gr_poly can't have any."""
    pieces = []
    for part in getattr(shape, "geoms", [shape]):
        if part.geom_type != "Polygon":
            continue
        if not part.interiors:
            pieces.append(part)
            continue
        # Cut vertically through the first hole, on a grid line where possible.
        left, _, right, _ = Polygon(part.interiors[0]).bounds
        cut = round((left + right) / 2)
        if not left < cut < right:
            cut = left + 0.5
        x0, y0, x1, y1 = part.bounds
        pieces += split_holes(part.intersection(box(x0, y0, cut, y1)))
        pieces += split_holes(part.intersection(box(cut, y0, x1, y1)))
    return pieces


def outline(polygon):
    """Return the corners of a polygon, without collinear points."""
    points = list(polygon.exterior.coords)[:-1]
    corners = []
    for i, (x, y) in enumerate(points):
        px, py = points[i - 1]
        nx, ny = points[(i + 1) % len(points)]
        if (x - px) * (ny - y) != (y - py) * (nx - x):
            corners.append((x, y))
    return corners


# --- output: outlines -> KiCad board snippet ---


def format_mm(value):
    return f"{round(value, 6) + 0.0:.6f}".rstrip("0").rstrip(".")


def format_header():
    layers = "".join(f'\t\t({num} "{name}" {kind})\n' for num, name, kind in LAYERS)
    return (
        "(kicad_pcb\n"
        "\t(version 20260206)\n"
        '\t(generator "pcbnew")\n'
        '\t(generator_version "10.0")\n'
        f"\t(layers\n{layers}\t)\n"
    )


def format_polygon(points, layer):
    coords = " ".join(f"(xy {format_mm(x)} {format_mm(y)})" for x, y in points)
    return (
        "\t(gr_poly\n"
        f"\t\t(pts {coords})\n"
        "\t\t(stroke (width 0) (type default))\n"
        "\t\t(fill yes)\n"
        f'\t\t(layer "{layer}")\n'
        f'\t\t(uuid "{uuid.uuid4()}")\n'
        "\t)\n"
    )


def bounds(shapes):
    """Return (left, top, right, bottom) of all the cells, in blocks."""
    cells = set().union(*(cells for cells, _ in shapes))
    cols, rows = zip(*cells)
    return min(cols), min(rows), max(cols) + 1, max(rows) + 1


def render(shapes, px):
    """Render [(cells, layers), ...] as a board snippet centred on the origin."""
    left, top, right, bottom = bounds(shapes)
    cx, cy = (left + right) / 2, (top + bottom) / 2
    body = ""
    for cells, layers in shapes:
        merged = unary_union([box(c, r, c + 1, r + 1) for c, r in cells])
        for polygon in split_holes(merged):
            points = [((x - cx) * px, (y - cy) * px) for x, y in outline(polygon)]
            body += "".join(format_polygon(points, layer) for layer in layers)
    return format_header() + body + ")\n"


# --- command line ---


def parse_layers(value):
    layers = value.split("+")
    for layer in layers:
        if layer not in LAYER_NAMES:
            raise argparse.ArgumentTypeError(f"unknown layer {layer!r}")
    return layers


def parse_mapping(value):
    char, separator, layers = value.partition("=")
    if len(char) != 1 or not separator:
        raise argparse.ArgumentTypeError(f"expected CHAR=LAYER[+LAYER], got {value!r}")
    return char, parse_layers(layers)


def parse_size(value):
    size = float(value)
    if not 0 < size < float("inf"):
        raise argparse.ArgumentTypeError("must be greater than 0")
    return size


def parse_args():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    modes = parser.add_subparsers(dest="mode", required=True)

    text = modes.add_parser("text", help="render a string in a Minecraft font")
    text.add_argument("string")
    text.add_argument("--font", choices=FONTS, default="default")
    text.add_argument(
        "--layer",
        type=parse_layers,
        default="F.SilkS",
        metavar="LAYER[+LAYER]",
        help="target layer(s), default F.SilkS",
    )

    grid = modes.add_parser("grid", help="render an ASCII art file")
    grid.add_argument("file")
    grid.add_argument(
        "--map",
        type=parse_mapping,
        action="append",
        metavar="CHAR=LAYER[+LAYER]",
        help='layer(s) for a character, repeatable, default "#=F.SilkS"',
    )

    for mode, height_help in (
        (text, "height of a capital letter in mm"),
        (grid, "height of the whole drawing in mm"),
    ):
        size = mode.add_mutually_exclusive_group()
        size.add_argument("--px", type=parse_size, help="mm per block, default 1")
        size.add_argument("--height", type=parse_size, help=height_help)
        mode.add_argument("-o", "--out", help="output file, default stdout")

    return parser.parse_args()


def main():
    args = parse_args()

    if args.mode == "text":
        shapes = [(cells, args.layer) for cells in text_cells(args.string, args.font)]
    else:
        mapping = args.map or [("#", ["F.SilkS"])]
        shapes = [(grid_cells(args.file, char), layers) for char, layers in mapping]
        shapes = [(cells, layers) for cells, layers in shapes if cells]
    if not shapes:
        raise ValueError("nothing to draw")

    left, top, right, bottom = bounds(shapes)
    px = args.px or 1.0
    if args.height:
        px = args.height / (CAP_HEIGHT if args.mode == "text" else bottom - top)

    board = render(shapes, px)
    if args.out:
        Path(args.out).write_text(board, encoding="utf-8")
    else:
        print(board, end="")
    width, height = (right - left) * px, (bottom - top) * px
    print(f"{width:.3f} x {height:.3f} mm, {px:.4f} mm/block", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(f"error: {error}")
