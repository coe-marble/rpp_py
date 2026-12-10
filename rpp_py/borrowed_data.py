"""Read-only Python byte views for fields marked with allowBorrowedData."""

from typing import Annotated

from pydantic import AfterValidator, InstanceOf


def _readonly_byte_view(view: memoryview) -> memoryview:
    if not view.c_contiguous:
        raise ValueError("Borrowed data requires a contiguous buffer")
    if view.ndim != 1 or view.format != "B":
        view = view.cast("B")
    # This protects writes through the view. The producer owns the buffer and
    # must keep its contents stable while a published view is in use.
    return view if view.readonly else view.toreadonly()


BorrowedData = bytes | Annotated[InstanceOf[memoryview], AfterValidator(_readonly_byte_view)]
