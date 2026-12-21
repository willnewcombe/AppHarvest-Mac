"""Render the original vector app mark into the ICNS container."""

import struct
from pathlib import Path
import cairosvg

root = Path(__file__).resolve().parents[1] / "AppHarvest.app/Contents/Resources"
parts = []
for tag, n in [
    ("icp4", 16),
    ("icp5", 32),
    ("icp6", 64),
    ("ic07", 128),
    ("ic08", 256),
    ("ic09", 512),
    ("ic10", 1024),
    ("ic11", 32),
    ("ic12", 64),
    ("ic13", 256),
    ("ic14", 512),
]:
    svg = (root / "mark.svg").read_text().replace("0 0 100 100", "-7 -7 114 114")
    data = cairosvg.svg2png(bytestring=svg.encode(), output_width=n, output_height=n)
    parts.append(tag.encode() + struct.pack(">I", 8 + len(data)) + data)
blob = b"".join(parts)
(root / "AppHarvest.icns").write_bytes(
    b"icns" + struct.pack(">I", len(blob) + 8) + blob
)
