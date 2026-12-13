"""Build the three original uppercase caption fonts. Run only to change the lettering.

Python 3.12 with fonttools 4.69.1 and shapely 2.2.0. No system fonts are read.
"""
import json
from pathlib import Path
from string import ascii_uppercase, digits

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from shapely import LineString, box, union_all
from shapely.affinity import affine_transform
from shapely.geometry.polygon import orient

# Pen strokes on a ten-unit cap height. A slash lifts the pen.
STROKES = {
    "A": "0,10 1.6,0 4.4,0 6,10/1,6.4 5,6.4",
    "B": "0,10 0,0 4,0 6,1.5 6,3.5 4,5 0,5/4,5 6,6.5 6,8.5 4,10 0,10",
    "C": "6,2 4,0 2,0 0,2 0,8 2,10 4,10 6,8",
    "D": "0,0 3,0 6,2.5 6,7.5 3,10 0,10 0,0",
    "E": "6,0 0,0 0,10 6,10/0,5 4,5",
    "F": "6,0 0,0 0,10/0,5 4,5",
    "G": "6,1 4,0 2,0 0,2 0,8 2,10 6,10 6,5 3.5,5",
    "H": "0,0 0,10/0,5 6,5/6,0 6,10",
    "I": "0,0 0,10",
    "J": "2,0 6,0 6,8 4,10 2,10 0,8",
    "K": "0,0 0,10/6,0 0,6/2.5,4 6,10",
    "L": "0,0 0,10 5,10",
    "M": "0,10 0,0 4,6 8,0 8,10",
    "N": "0,10 0,0 6,10 6,0",
    "O": "2,0 4,0 6,2 6,8 4,10 2,10 0,8 0,2 2,0",
    "P": "0,10 0,0 4,0 6,2 6,4 4,6 0,6",
    "Q": "2,0 4,0 6,2 6,8 4,10 2,10 0,8 0,2 2,0/3.5,7 6.5,10.5",
    "R": "0,10 0,0 4,0 6,2 6,3.5 4,5.5 0,5.5/3,5.5 6,10",
    "S": "6,1 4.5,0 2,0 0,1.5 0,3.5 2,5 4,5 6,6.5 6,8.5 4,10 1.5,10 0,9",
    "T": "0,0 6,0/3,0 3,10",
    "U": "0,0 0,8 2,10 4,10 6,8 6,0",
    "V": "0,0 2.7,10 3.3,10 6,0",
    "W": "0,0 1,10 4,5 7,10 8,0",
    "X": "0,0 6,10/6,0 0,10",
    "Y": "0,0 3,5 6,0/3,5 3,10",
    "Z": "0,0 6,0 0,10 6,10",
    "0": "2,0 4,0 6,2 6,8 4,10 2,10 0,8 0,2 2,0/0,8 6,2",
    "1": "0,2 3,0 3,10/0,10 6,10",
    "2": "0,2 2,0 4,0 6,2 6,4 0,9 0,10 6,10",
    "3": "0,1 2,0 4,0 6,2 6,3 4,5 2,5/4,5 6,7 6,8 4,10 2,10 0,9",
    "4": "5,10 5,0 4,0 0,6 0,7 7,7",
    "5": "6,0 0,0 0,4.5 4,4.5 6,6.5 6,8 4,10 1,10 0,9",
    "6": "5,0 3,0 0,3 0,8 2,10 4,10 6,8 6,6 4,4.5 0,4.5",
    "7": "0,0 6,0 2,10",
    "8": "2,5 0,3 0,2 2,0 4,0 6,2 6,3 4,5 2,5 0,7 0,8 2,10 4,10 6,8 6,7 4,5",
    "9": "1,10 3,10 6,7 6,2 4,0 2,0 0,2 0,4 2,5.5 6,5.5",
    "'": "1,0 0,2", "*": "0,2 5,2/1,0 4,4/4,0 1,4", "_": "0,11 6,11",
}

# Respawn's seven scan lines, each stored as a five-bit row.
TILES = dict(zip(ascii_uppercase + digits + "'*_", [
    "0e11111f111111","1e11111e11111e","0f10101010100f","1c12111111121c",
    "1f10101e10101f","1f10101e101010","0f10101711110f","1111111f111111",
    "0e04040404040e","0702020202120c","11121418141211","1010101010101f",
    "111b1515111111","11191915131311","0e11111111110e","1e11111e101010",
    "0e11111115120d","1e11111e141211","0f10100e01011e","1f040404040404",
    "1111111111110e","111111110a0a04","11111115151b11","11110a040a1111",
    "11110a04040404","1f01020408101f","0e11131519110e","040c040404040e",
    "0e11010204081f","1e01010601011e","02060a121f0202","1f10101e01011e",
    "0e10101e11110e","1f010204080808","0e11110e11110e","0e11110f01010e",
    "04040800000000","150e1f0e150000","0000000000001f",
], strict=True))


def outline(letter, style):
    if style == "Respawn":
        rows = bytes.fromhex(TILES[letter])
        return union_all([box(x*101, (6-y)*114, x*101+147, (6-y)*114+134)
                          for y, row in enumerate(rows) for x in range(5) if row & (16 >> x)])
    round_tip = style == "Mochi"
    paths = []
    for stroke in STROKES[letter].split("/"):
        points = [tuple(map(float, pair.split(","))) for pair in stroke.split()]
        if round_tip:
            # Soften turns, keeping stroke endings and junctions in place.
            for _ in range(2):
                points = [points[0]] + [((1-t)*x+t*u, (1-t)*y+t*v)
                                        for (x, y), (u, v) in zip(points, points[1:])
                                        for t in (.22, .78)] + [points[-1]]
        paths.append(LineString(points).buffer(1.48 if round_tip else 1.28,
                     cap_style="round" if round_tip else "square",
                     join_style="round" if round_tip else "mitre", mitre_limit=1.35))
    if round_tip:
        # A slightly bouncing baseline gives each letter its own posture.
        tilt = (ord(letter) % 5 - 2) * 2.6
        return affine_transform(union_all(paths), [78, tilt, -tilt, -61, -5*tilt, 714+3*tilt])
    return affine_transform(union_all(paths), [53, -14, 0, -64, 140, 738])


def build(style, output):
    family = "Clips " + style
    font = FontBuilder(1000, isTTF=True)
    glyphs, metrics, cmap = {}, {}, {}
    for char in ["", " ", *STROKES]:
        name = f"uni{ord(char):04X}" if char else ".notdef"
        pen = TTGlyphPen(None)
        advance, bearing = 300, 0
        if char:
            cmap[ord(char)] = name
            cmap[ord(char.lower())] = name
        if char.strip():
            shape = outline(char, style)
            left, _, right, _ = shape.bounds
            bearing = 34 if style != "Apex" else 2
            advance = round(right-left) + 2*bearing
            for polygon in getattr(shape, "geoms", [shape]):
                polygon = orient(polygon, sign=-1)
                for ring in [polygon.exterior, *polygon.interiors]:
                    pts = [(round(x-left)+bearing, round(y)) for x,y in ring.coords[:-1]]
                    pen.moveTo(pts[0])
                    for pt in pts[1:]:
                        pen.lineTo(pt)
                    pen.closePath()
        glyphs[name] = pen.glyph()
        metrics[name] = advance, bearing
    font.setupGlyphOrder(list(glyphs))
    font.setupCharacterMap(cmap)
    font.setupGlyf(glyphs)
    font.setupHorizontalMetrics(metrics)
    font.setupHorizontalHeader(ascent=910, descent=-90)
    font.setupNameTable(dict(familyName=family, styleName="Regular", fullName=family,
                             psName=family.replace(" ", ""), uniqueFontIdentifier=family+" 1.0"))
    font.setupOS2(sTypoAscender=910, sTypoDescender=-90, usWinAscent=910, usWinDescent=90)
    font.setupPost()
    font.font.recalcTimestamp = False
    font.font["head"].created = font.font["head"].modified = 3800000000
    font.save(output / f"Clips{style}.ttf")
    return {chr(c): metrics[g][0] for c,g in cmap.items() if not chr(c).islower()}


if __name__ == "__main__":
    assets = Path(__file__).resolve().parents[1] / "clips/assets"
    widths = {style: build(style, assets) for style in ("Apex", "Mochi", "Respawn")}
    (assets / "caption-widths.json").write_text(json.dumps(widths, indent=2)+"\n", encoding="utf-8")
