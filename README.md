# mc2kicad

Turn Minecraft text and pixel art into polygons you can paste straight into the KiCad PCB editor.

!["Creeper Inside" in the default and enchanting table fonts, drawn as white silkscreen on a green board](docs/preview.svg)

- **Text** in the default Minecraft font or the enchanting table font
- **Pixel art** from a plain ASCII file, with each character mapped to one or more layers
- **Plain board graphics** (`gr_poly`), with no footprint wrapper

## Install

You need Python 3.9 or newer.

```sh
git clone https://github.com/zbigos/mc2kicad
cd mc2kicad
pip install -r requirements.txt
```

The fonts are downloaded the first time you use them and cached in `~/.cache/mc2kicad`.

## Use

1. Generate a file:

   ```sh
   python mc2kicad.py text "Creeper Inside" --height 1.5 -o label.txt
   ```

2. Open `label.txt` and copy everything in it.
3. Paste into the KiCad PCB editor.

Without `-o`, the output goes to the terminal.

### Text

```sh
python mc2kicad.py text "1V0 CORE" --height 1.2 -o core.txt
python mc2kicad.py text "Creeper Inside" --font enchanting --height 1.5 -o secret.txt
```

`--height` is the height of a capital letter, which is 7 font pixels. Letters with descenders, such as `g`, go one pixel lower.

| Font | Characters |
| --- | --- |
| `default` | Printable ASCII |
| `enchanting` | `A`–`Z` and spaces; upper and lower case look the same |

The enchanting table font has no digits or punctuation, so the script stops with an error if you use them.

### Pixel art

Draw your art in a text file, one character per block. For example, `art.txt`:

```text
#####
#.Y.#
#YYY#
#.Y.#
#####
```

Then map each character to its layers:

```sh
python mc2kicad.py grid art.txt --px 0.5 \
  --map "#=F.SilkS" \
  --map "Y=F.Cu+F.Mask" \
  -o art-paste.txt
```

Characters you don't map are left empty. Without `--map`, `#` goes to `F.SilkS`.

### Options

| Option | Mode | Meaning |
| --- | --- | --- |
| `--px MM` | both | Size of one block. Default: 1 mm |
| `--height MM` | both | Capital height for text, total height for pixel art. Use instead of `--px` |
| `-o FILE` | both | Output file |
| `--font NAME` | text | `default` or `enchanting` |
| `--layer LAYER` | text | Target layer. Default: `F.SilkS` |
| `--map CHAR=LAYER` | grid | Layer for a character. Repeat for more characters |

Join layers with `+` to draw the same shape on each of them.

## Picking layers

| Look | Layers |
| --- | --- |
| Silkscreen | `F.SilkS` |
| Exposed, plated copper (gold with ENIG) | `F.Cu+F.Mask` |
| Copper under solder mask | `F.Cu` |
| Bare board, if there is no copper there | `F.Mask` |

For the back of the board, use the `B.` layers and mirror the result in KiCad.

## Before you order

- **Check the block size.** Strokes and gaps are one block wide. At `--height 1.2` that is 0.17 mm, which is close to the silkscreen limit of many fabs. The script prints the block size on every run.
- **Copper art is real copper.** It has no net, so keep it clear of tracks and pads, and run DRC.

## KiCad version

The output uses the KiCad 10 board format. Older versions may refuse to paste it.

## Credits

The fonts belong to Mojang. They aren't included here; the script downloads them from [InventivetalentDev/minecraft-assets](https://github.com/InventivetalentDev/minecraft-assets). This project isn't affiliated with Mojang or Microsoft.
