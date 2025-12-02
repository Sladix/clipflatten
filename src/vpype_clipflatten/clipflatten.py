import re
import xml.etree.ElementTree as ET
from pathlib import Path

import click
import numpy as np
import vpype_cli
from shapely.geometry import LineString, MultiLineString, Polygon
from shapely.ops import unary_union
from shapely import affinity
from svgpathtools import parse_path
from vpype import LineCollection


SVG_NS = "{http://www.w3.org/2000/svg}"


def path_to_polygon(d: str, samples: int = 200) -> Polygon:
    """Convert SVG path data into a polygon approximation."""
    if not d or not d.strip():
        return Polygon()
    try:
        path = parse_path(d)
        pts = []
        for t in np.linspace(0, 1, samples):
            z = path.point(t)
            pts.append((z.real, z.imag))
        if len(pts) < 3:
            return Polygon()
        return Polygon(pts)
    except Exception:
        return Polygon()


def path_to_linestring(d: str, samples: int = 200) -> LineString:
    """Convert SVG path data into a LineString."""
    if not d or not d.strip():
        return LineString()
    try:
        path = parse_path(d)
        pts = []
        for t in np.linspace(0, 1, samples):
            z = path.point(t)
            pts.append((z.real, z.imag))
        if len(pts) < 2:
            return LineString()
        return LineString(pts)
    except Exception:
        return LineString()


def rect_to_polygon(x: float, y: float, width: float, height: float, rx: float = 0, ry: float = 0) -> Polygon:
    """Convert SVG rect to polygon."""
    if rx == 0 and ry == 0:
        return Polygon([(x, y), (x + width, y), (x + width, y + height), (x, y + height)])
    # Rounded rectangle - approximate with path
    if rx == 0:
        rx = ry
    if ry == 0:
        ry = rx
    rx = min(rx, width / 2)
    ry = min(ry, height / 2)
    pts = []
    # Top edge (left to right)
    pts.append((x + rx, y))
    pts.append((x + width - rx, y))
    # Top-right corner
    for t in np.linspace(0, np.pi / 2, 20):
        pts.append((x + width - rx + rx * np.sin(t), y + ry - ry * np.cos(t)))
    # Right edge
    pts.append((x + width, y + ry))
    pts.append((x + width, y + height - ry))
    # Bottom-right corner
    for t in np.linspace(0, np.pi / 2, 20):
        pts.append((x + width - rx + rx * np.cos(t), y + height - ry + ry * np.sin(t)))
    # Bottom edge
    pts.append((x + width - rx, y + height))
    pts.append((x + rx, y + height))
    # Bottom-left corner
    for t in np.linspace(0, np.pi / 2, 20):
        pts.append((x + rx - rx * np.sin(t), y + height - ry + ry * np.cos(t)))
    # Left edge
    pts.append((x, y + height - ry))
    pts.append((x, y + ry))
    # Top-left corner
    for t in np.linspace(0, np.pi / 2, 20):
        pts.append((x + rx - rx * np.cos(t), y + ry - ry * np.sin(t)))
    return Polygon(pts)


def circle_to_polygon(cx: float, cy: float, r: float, samples: int = 100) -> Polygon:
    """Convert SVG circle to polygon."""
    pts = []
    for t in np.linspace(0, 2 * np.pi, samples):
        pts.append((cx + r * np.cos(t), cy + r * np.sin(t)))
    return Polygon(pts)


def ellipse_to_polygon(cx: float, cy: float, rx: float, ry: float, samples: int = 100) -> Polygon:
    """Convert SVG ellipse to polygon."""
    pts = []
    for t in np.linspace(0, 2 * np.pi, samples):
        pts.append((cx + rx * np.cos(t), cy + ry * np.sin(t)))
    return Polygon(pts)


def polygon_to_polygon(points_str: str) -> Polygon:
    """Convert SVG polygon points to shapely Polygon."""
    pts = parse_points(points_str)
    if len(pts) < 3:
        return Polygon()
    return Polygon(pts)


def polyline_to_linestring(points_str: str) -> LineString:
    """Convert SVG polyline points to shapely LineString."""
    pts = parse_points(points_str)
    if len(pts) < 2:
        return LineString()
    return LineString(pts)


def parse_points(points_str: str) -> list:
    """Parse SVG points attribute (used by polygon and polyline)."""
    points_str = points_str.strip()
    # Handle both comma and space separated values
    numbers = re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", points_str)
    pts = []
    for i in range(0, len(numbers) - 1, 2):
        pts.append((float(numbers[i]), float(numbers[i + 1])))
    return pts


def line_to_linestring(x1: float, y1: float, x2: float, y2: float) -> LineString:
    """Convert SVG line to LineString."""
    return LineString([(x1, y1), (x2, y2)])


def parse_transform(transform_str: str):
    """Parse SVG transform attribute and return transformation matrix components."""
    if not transform_str:
        return None

    transforms = []
    # Find all transform functions
    pattern = r"(matrix|translate|scale|rotate|skewX|skewY)\s*\(([^)]+)\)"
    for match in re.finditer(pattern, transform_str):
        func = match.group(1)
        args = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", match.group(2))]
        transforms.append((func, args))

    return transforms if transforms else None


def apply_transform(geom, transforms):
    """Apply SVG transforms to a shapely geometry."""
    if not transforms or geom.is_empty:
        return geom

    for func, args in transforms:
        if func == "translate":
            tx = args[0] if len(args) > 0 else 0
            ty = args[1] if len(args) > 1 else 0
            geom = affinity.translate(geom, tx, ty)
        elif func == "scale":
            sx = args[0] if len(args) > 0 else 1
            sy = args[1] if len(args) > 1 else sx
            geom = affinity.scale(geom, sx, sy, origin=(0, 0))
        elif func == "rotate":
            angle = args[0] if len(args) > 0 else 0
            cx = args[1] if len(args) > 1 else 0
            cy = args[2] if len(args) > 2 else 0
            geom = affinity.rotate(geom, angle, origin=(cx, cy))
        elif func == "skewX":
            angle = args[0] if len(args) > 0 else 0
            geom = affinity.skew(geom, xs=angle, origin=(0, 0))
        elif func == "skewY":
            angle = args[0] if len(args) > 0 else 0
            geom = affinity.skew(geom, ys=angle, origin=(0, 0))
        elif func == "matrix":
            if len(args) >= 6:
                a, b, c, d, e, f = args[:6]
                geom = affinity.affine_transform(geom, [a, b, c, d, e, f])

    return geom


def get_float_attr(elem, attr: str, default: float = 0.0) -> float:
    """Get float attribute from element, handling units."""
    val = elem.get(attr)
    if val is None:
        return default
    # Remove common units (px, pt, etc.) - simplified handling
    val = re.sub(r"(px|pt|mm|cm|in|em|ex|%)$", "", val.strip())
    try:
        return float(val)
    except ValueError:
        return default


def element_to_clip_polygon(elem, samples: int = 200) -> Polygon:
    """Convert an SVG element to a clip polygon."""
    tag = elem.tag.replace(SVG_NS, "")

    if tag == "path":
        d = elem.get("d", "")
        return path_to_polygon(d, samples)
    elif tag == "rect":
        x = get_float_attr(elem, "x", 0)
        y = get_float_attr(elem, "y", 0)
        width = get_float_attr(elem, "width", 0)
        height = get_float_attr(elem, "height", 0)
        rx = get_float_attr(elem, "rx", 0)
        ry = get_float_attr(elem, "ry", 0)
        return rect_to_polygon(x, y, width, height, rx, ry)
    elif tag == "circle":
        cx = get_float_attr(elem, "cx", 0)
        cy = get_float_attr(elem, "cy", 0)
        r = get_float_attr(elem, "r", 0)
        return circle_to_polygon(cx, cy, r, samples)
    elif tag == "ellipse":
        cx = get_float_attr(elem, "cx", 0)
        cy = get_float_attr(elem, "cy", 0)
        rx = get_float_attr(elem, "rx", 0)
        ry = get_float_attr(elem, "ry", 0)
        return ellipse_to_polygon(cx, cy, rx, ry, samples)
    elif tag == "polygon":
        points = elem.get("points", "")
        return polygon_to_polygon(points)
    elif tag in ("polyline", "line"):
        # For clipping, treat polyline/line as degenerate - skip
        return Polygon()

    return Polygon()


def element_to_geometry(elem, samples: int = 200):
    """Convert an SVG element to shapely geometry (LineString or Polygon outline)."""
    tag = elem.tag.replace(SVG_NS, "")

    if tag == "path":
        d = elem.get("d", "")
        return path_to_linestring(d, samples)
    elif tag == "rect":
        x = get_float_attr(elem, "x", 0)
        y = get_float_attr(elem, "y", 0)
        width = get_float_attr(elem, "width", 0)
        height = get_float_attr(elem, "height", 0)
        rx = get_float_attr(elem, "rx", 0)
        ry = get_float_attr(elem, "ry", 0)
        poly = rect_to_polygon(x, y, width, height, rx, ry)
        return LineString(poly.exterior.coords) if not poly.is_empty else LineString()
    elif tag == "circle":
        cx = get_float_attr(elem, "cx", 0)
        cy = get_float_attr(elem, "cy", 0)
        r = get_float_attr(elem, "r", 0)
        poly = circle_to_polygon(cx, cy, r, samples)
        return LineString(poly.exterior.coords) if not poly.is_empty else LineString()
    elif tag == "ellipse":
        cx = get_float_attr(elem, "cx", 0)
        cy = get_float_attr(elem, "cy", 0)
        rx = get_float_attr(elem, "rx", 0)
        ry = get_float_attr(elem, "ry", 0)
        poly = ellipse_to_polygon(cx, cy, rx, ry, samples)
        return LineString(poly.exterior.coords) if not poly.is_empty else LineString()
    elif tag == "polygon":
        points = elem.get("points", "")
        poly = polygon_to_polygon(points)
        return LineString(poly.exterior.coords) if not poly.is_empty else LineString()
    elif tag == "polyline":
        points = elem.get("points", "")
        return polyline_to_linestring(points)
    elif tag == "line":
        x1 = get_float_attr(elem, "x1", 0)
        y1 = get_float_attr(elem, "y1", 0)
        x2 = get_float_attr(elem, "x2", 0)
        y2 = get_float_attr(elem, "y2", 0)
        return line_to_linestring(x1, y1, x2, y2)

    return LineString()


def parse_clip_path_url(clip_path_attr: str) -> str | None:
    """Extract clip path ID from url(#id) format."""
    if not clip_path_attr:
        return None
    match = re.search(r"url\s*\(\s*#([^)]+)\s*\)", clip_path_attr)
    return match.group(1) if match else None


def build_clippath_dict(root, samples: int = 200) -> dict:
    """Build dictionary of clipPath ID -> polygon."""
    clippath_dict = {}

    # Find all clipPath elements
    for clippath in root.iter(f"{SVG_NS}clipPath"):
        clip_id = clippath.get("id")
        if not clip_id:
            continue

        # Collect all shapes in this clipPath and union them
        polygons = []
        for child in clippath:
            poly = element_to_clip_polygon(child, samples)
            # Apply transform if present
            transform = parse_transform(child.get("transform"))
            if transform:
                poly = apply_transform(poly, transform)
            if not poly.is_empty:
                polygons.append(poly)

        if polygons:
            if len(polygons) == 1:
                clippath_dict[clip_id] = polygons[0]
            else:
                clippath_dict[clip_id] = unary_union(polygons)

    return clippath_dict


def _shapely_to_lines(geom) -> LineCollection:
    """Convert shapely geometry back to vpype LineCollection."""
    lc = LineCollection()
    if geom.is_empty:
        return lc
    if isinstance(geom, LineString):
        if len(geom.coords) >= 2:
            lc.append([complex(x, y) for x, y in geom.coords])
    elif isinstance(geom, MultiLineString):
        for ls in geom.geoms:
            if len(ls.coords) >= 2:
                lc.append([complex(x, y) for x, y in ls.coords])
    else:
        # Handle GeometryCollection or other types
        if hasattr(geom, "geoms"):
            for g in geom.geoms:
                sub_lc = _shapely_to_lines(g)
                for line in sub_lc:
                    lc.append(line)
    return lc


def process_element(elem, clippath_dict: dict, current_clip: Polygon | None,
                    accumulated_transform: list | None, samples: int, results: list):
    """Recursively process SVG element and its children."""
    tag = elem.tag.replace(SVG_NS, "")

    # Skip defs, clipPath, and other non-visual elements
    if tag in ("defs", "clipPath", "mask", "symbol", "marker", "pattern",
               "linearGradient", "radialGradient", "style", "title", "desc", "metadata"):
        return

    # Get element's transform
    elem_transform = parse_transform(elem.get("transform"))

    # Combine with accumulated transform
    if accumulated_transform and elem_transform:
        new_transform = accumulated_transform + elem_transform
    elif elem_transform:
        new_transform = elem_transform
    else:
        new_transform = accumulated_transform

    # Check for clip-path attribute
    clip_url = parse_clip_path_url(elem.get("clip-path"))
    if clip_url and clip_url in clippath_dict:
        clip_poly = clippath_dict[clip_url]
        # Apply accumulated transform to clip polygon
        if new_transform:
            clip_poly = apply_transform(clip_poly, new_transform)
        # Intersect with current clip if any
        if current_clip and not current_clip.is_empty:
            clip_poly = current_clip.intersection(clip_poly)
        new_clip = clip_poly
    else:
        new_clip = current_clip

    # Process visual elements
    visual_tags = ("path", "rect", "circle", "ellipse", "polygon", "polyline", "line")
    if tag in visual_tags:
        geom = element_to_geometry(elem, samples)
        if not geom.is_empty:
            # Apply accumulated transform
            if new_transform:
                geom = apply_transform(geom, new_transform)
            # Apply clip if any
            if new_clip and not new_clip.is_empty:
                geom = geom.intersection(new_clip)
            if not geom.is_empty:
                results.append(geom)

    # Process children (for groups, svg, etc.)
    if tag in ("g", "svg", "a", "switch"):
        for child in elem:
            process_element(child, clippath_dict, new_clip, new_transform, samples, results)


def parse_svg_with_clips(svg_path: Path, samples: int = 200) -> list:
    """Parse SVG file and return list of clipped geometries."""
    tree = ET.parse(svg_path)
    root = tree.getroot()

    # Build clipPath dictionary
    clippath_dict = build_clippath_dict(root, samples)

    # Process all elements
    results = []
    process_element(root, clippath_dict, None, None, samples, results)

    return results


@click.command()
@click.argument("svg_file", type=click.Path(exists=True))
@click.option(
    "--samples", "-s",
    type=int,
    default=200,
    help="Number of samples to approximate curved paths (default: 200).",
)
@vpype_cli.generator
def clipflatten(svg_file: str, samples: int) -> LineCollection:
    """
    Read an SVG file and flatten clipPaths into geometry.

    This command reads an SVG file, finds all clipPath definitions and their
    associations, and clips each element according to its assigned clipPath.
    Elements without a clip-path attribute are included unchanged.

    Unlike the standard 'read' command, this preserves clipPath associations
    and applies them during import.

    Example usage:
        vpype clipflatten input.svg write output.svg
        vpype clipflatten input.svg linemerge linesort write output.svg
    """
    svg_path = Path(svg_file)
    geometries = parse_svg_with_clips(svg_path, samples)

    lc = LineCollection()

    for geom in geometries:
        lines = _shapely_to_lines(geom)
        for line in lines:
            lc.append(line)

    return lc


clipflatten.help_group = "Plugins"
