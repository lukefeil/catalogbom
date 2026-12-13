"""Deterministic report-only first-fit-decreasing cross-cut allocation in millimeters."""

import math

from .errors import CatalogBOMError


def crosscutKerf(available, length, kerf):
    """Exact usable lengths need no cross-cut; splits must have room for the blade."""
    if abs(available - length) <= 1e-7:
        return 0
    return kerf if length + kerf <= available + 1e-7 else None


def planCuts(stockLength, kerf, cutLengths, endTrim=0):
    """Charge kerf only for splits, trying older stock pieces first."""
    for value, name in ((stockLength, "Stock length"), (kerf, "Kerf"), (endTrim, "End trim")):
        if not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise CatalogBOMError("{name} must be a finite nonnegative length.", name=name)
    capacity = stockLength - 2 * endTrim
    if capacity <= 0:
        raise ValueError("Stock must have usable length after end trimming.")
    for length in cutLengths:
        if not isinstance(length, (int, float)) or not math.isfinite(length) or length <= 0:
            raise ValueError("Cut lengths must be finite and positive.")
    pieces = []
    allocations = []
    unfulfilled = []
    for demandIndex in sorted(range(len(cutLengths)), key=lambda index: (-cutLengths[index], index)):
        length = cutLengths[demandIndex]
        if crosscutKerf(capacity, length, kerf) is None:
            unfulfilled.append({"demandIndex": demandIndex, "reason": "Finished length plus kerf exceeds usable stock length"})
            continue
        pieceIndex = next((index for index, piece in enumerate(pieces) if crosscutKerf(piece["remaining"], length, kerf) is not None), None)
        if pieceIndex is None:
            pieceIndex = len(pieces)
            pieces.append({"number": pieceIndex + 1, "remaining": capacity, "cuts": []})
        piece = pieces[pieceIndex]
        actualKerf = crosscutKerf(piece["remaining"], length, kerf)
        required = length + actualKerf
        piece["remaining"] = max(0, piece["remaining"] - required)
        piece["cuts"].append(length)
        allocations.append({"demandIndex": demandIndex, "stockPiece": pieceIndex + 1,
                            "length": length, "kerf": actualKerf, "remaining": piece["remaining"]})
    return {"pieces": pieces, "allocations": allocations, "unfulfilled": unfulfilled}


def planPanels(stockLength, stockWidth, kerf, sizes, endTrim=0):
    """First-fit full-width strips; lateral offcuts are discarded, not nested."""
    planCuts(stockLength, kerf, [], endTrim)
    if not math.isfinite(stockWidth) or stockWidth <= 0:
        raise ValueError("Stock width must be positive.")
    for length, width in sizes:
        if not all(math.isfinite(value) and value > 0 for value in (length, width)):
            raise ValueError("Finished length and width must be positive.")
    pieces, allocations, unfulfilled = [], [], []
    capacity = stockLength - 2 * endTrim
    for demandIndex in sorted(range(len(sizes)), key=lambda index: (-sizes[index][0] * sizes[index][1], -max(sizes[index]), index)):
        length, width = sizes[demandIndex]
        rotated = False
        if width > stockWidth + 1e-7:
            length, width = width, length
            rotated = True
        ripKerf = kerf if width < stockWidth - 1e-7 else 0
        if width + ripKerf > stockWidth + 1e-7 or crosscutKerf(capacity, length, kerf) is None:
            unfulfilled.append({"demandIndex": demandIndex, "reason": "Piece does not fit the stock strip including kerf"})
            continue
        pieceIndex = next((index for index, piece in enumerate(pieces) if crosscutKerf(piece["remaining"], length, kerf) is not None), None)
        if pieceIndex is None:
            pieceIndex = len(pieces)
            pieces.append({"number": pieceIndex + 1, "remaining": capacity, "cuts": []})
        piece = pieces[pieceIndex]
        actualKerf = crosscutKerf(piece["remaining"], length, kerf)
        piece["remaining"] = max(0, piece["remaining"] - length - actualKerf)
        piece["cuts"].append((length, width))
        allocations.append({"demandIndex": demandIndex, "stockPiece": pieceIndex + 1,
                            "length": length, "width": width, "kerf": actualKerf, "ripKerf": ripKerf,
                            "discardedWidth": max(0, stockWidth - width - ripKerf),
                            "rotated": rotated, "remaining": piece["remaining"]})
    return {"pieces": pieces, "allocations": allocations, "unfulfilled": unfulfilled}