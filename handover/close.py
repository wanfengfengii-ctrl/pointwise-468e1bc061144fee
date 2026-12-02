import sqlite3
from dataclasses import dataclass

from capture.requests import refresh_show_captures
from display.receipts import ReceiptLedger
from handover.books import BookStore, HandoverBook
from handover.capture_index import build_capture_index
from handover.display_index import build_display_index
from handover.shift_cut import ShiftCutOrder, ShiftCutStore, capture_is_old_shift
from program.release import ShowBookStore


@dataclass(frozen=True, slots=True)
class CloseResult:
    book_id: str
    show_id: str
    pending: tuple[str, ...] = ()
    book: HandoverBook | None = None
    http_status: int = 200

    def view(self) -> dict:
        if self.book is None:
            return {'book_id': self.book_id, 'show_id': self.show_id,
                    'status': 'pending', 'pending': list(self.pending)}
        return {'book_id': self.book_id, 'show_id': self.show_id,
                'status': 'sealed', 'book': self.book.view()}


def close_show(db: sqlite3.Connection, show_id: str, book_id: str) -> CloseResult:
    ShowBookStore(db).require(show_id)
    order = ShiftCutStore(db).for_show(show_id)
    if order is not None:
        if order.book_id != book_id:
            raise FileExistsError('book_conflict')
        return close_shift_cut(db, order)

    books = BookStore(db)
    previous = books.find(book_id)
    if previous is not None:
        if previous.show_id != show_id:
            raise FileExistsError('book_conflict')
        if previous.book is not None:
            return CloseResult(book_id, show_id, book=previous.book)
    if ShiftCutStore(db).find(book_id) is not None:
        raise FileExistsError('book_conflict')

    captures = build_capture_index(refresh_show_captures(db, show_id))
    if captures.pending:
        books.save_pending(book_id, show_id, captures.pending)
        return CloseResult(book_id, show_id, pending=captures.pending)

    display = build_display_index(ReceiptLedger(db).for_show(show_id))
    book = HandoverBook.from_indexes(book_id, show_id, display, captures)
    books.freeze(book)
    return CloseResult(book_id, show_id, book=book)


def close_shift_cut(db: sqlite3.Connection, order: ShiftCutOrder) -> CloseResult:
    books = BookStore(db)
    if order.status == 'sealed':
        record = books.find(order.book_id)
        if record is None or record.book is None:
            raise RuntimeError('sealed shift cut is missing its book')
        return CloseResult(order.book_id, order.show_id, book=record.book)

    records = refresh_show_captures(db, order.show_id)
    old_shift = tuple(
        record for record in records
        if capture_is_old_shift(db, record.press_id, order.cut)
    )
    captures = build_capture_index(old_shift)
    if captures.pending:
        return CloseResult(order.book_id, order.show_id,
                           pending=captures.pending, http_status=202)

    receipts = ReceiptLedger(db).for_show(order.show_id)
    display = build_display_index(tuple(
        receipt for receipt in receipts if receipt.sequence <= order.cut[receipt.screen]
    ))
    book = HandoverBook.from_indexes(order.book_id, order.show_id, display, captures,
                                     cut=order.cut)
    books.freeze(book)
    ShiftCutStore(db).mark_sealed(order.book_id)
    return CloseResult(order.book_id, order.show_id, book=book)
