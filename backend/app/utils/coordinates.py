from app.schemas.assessment import BoundingBox, Region


def validated_region(page: int, bbox: BoundingBox, page_width: float, page_height: float) -> Region:
    """Clamp only sub-pixel/rounding overflow; reject materially invalid regions."""
    overflow_x = bbox.x + bbox.width - page_width
    overflow_y = bbox.y + bbox.height - page_height
    if overflow_x > 1 or overflow_y > 1:
        raise ValueError("region materially exceeds page bounds")
    clamped = BoundingBox(
        x=min(bbox.x, page_width),
        y=min(bbox.y, page_height),
        width=min(bbox.width, page_width - bbox.x),
        height=min(bbox.height, page_height - bbox.y),
    )
    return Region(page=page, bbox=clamped, pageWidth=page_width, pageHeight=page_height)


def gemini_box_to_bbox(box_2d: list[int | float] | tuple[float, ...], page_width: float, page_height: float) -> BoundingBox:
    """Convert Gemini [ymin, xmin, ymax, xmax] (0-1000 normalized scale) to pixel BoundingBox."""
    if len(box_2d) != 4:
        raise ValueError(f"box_2d must have 4 elements [ymin, xmin, ymax, xmax], got {box_2d}")
    ymin, xmin, ymax, xmax = [float(v) for v in box_2d]
    if ymin > ymax:
        ymin, ymax = ymax, ymin
    if xmin > xmax:
        xmin, xmax = xmax, xmin

    # Clamp normalized coordinates to [0, 1000]
    ymin = max(0.0, min(1000.0, ymin))
    xmin = max(0.0, min(1000.0, xmin))
    ymax = max(ymin + 1.0, min(1000.0, ymax))
    xmax = max(xmin + 1.0, min(1000.0, xmax))

    x = (xmin / 1000.0) * page_width
    y = (ymin / 1000.0) * page_height
    width = ((xmax - xmin) / 1000.0) * page_width
    height = ((ymax - ymin) / 1000.0) * page_height

    # Ensure within bounds
    x = max(0.0, min(x, page_width - 1.0))
    y = max(0.0, min(y, page_height - 1.0))
    width = max(1.0, min(width, page_width - x))
    height = max(1.0, min(height, page_height - y))

    return BoundingBox(x=round(x, 2), y=round(y, 2), width=round(width, 2), height=round(height, 2))


def gemini_box_to_region(
    box_2d: list[int | float] | tuple[float, ...], page: int, page_width: float, page_height: float
) -> Region:
    """Convert Gemini [ymin, xmin, ymax, xmax] (0-1000 normalized scale) to a validated Region."""
    bbox = gemini_box_to_bbox(box_2d, page_width, page_height)
    return validated_region(page, bbox, page_width, page_height)


def css_box(region: Region) -> dict[str, float]:
    box = region.bbox
    return {
        "left": box.x / region.pageWidth * 100,
        "top": box.y / region.pageHeight * 100,
        "width": box.width / region.pageWidth * 100,
        "height": box.height / region.pageHeight * 100,
    }

