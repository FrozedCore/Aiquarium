import xml.etree.ElementTree as ET
from pathlib import Path

root = ET.parse(Path("diagram.drawio")).getroot()

nodes = {}
edges = []

for cell in root.iter("mxCell"):
    cid = cell.attrib.get("id")
    val = (cell.attrib.get("value") or "").strip().replace("\n", " ")
    if cell.attrib.get("vertex") == "1":
        nodes[cid] = val
    elif cell.attrib.get("edge") == "1":
        edges.append((cell.attrib.get("source"), cell.attrib.get("target"), val))

for src, dst, label in edges:
    s = nodes.get(src, src)
    d = nodes.get(dst, dst)
    print(f"{s} --[{label}]--> {d}" if label else f"{s} --> {d}")