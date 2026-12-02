import json
import sqlite3
from dataclasses import dataclass

from capture.records import CaptureStore
from display.session import ScreenStore
from display.trigger import PressStore
from handover.books import BookStore
from program.layout import SCREEN_POSITIONS
from program.release import ShowBookStore

# The whole service publicly fixes each shift cut when the order opens.
POLICY = 'at_open'


@dataclass(frozen=True, slots=True)
class ShiftCutOrder:
    book_id: str
    show_id: str
    bounds: dict[str, tuple[int, int]]
    policy: str
    status: str
    cut: dict[str, int] | None

    def view(self) -> dict:
        return {
            'show_id': self.show_id,
            'book_id': self.book_id,
            'bounds': {screen: list(pair) for screen, pair in self.bounds.items()},
            'policy': self.policy,
            'status': self.status,
            'cut': None if self.cut is None else dict(self.cut),
        }


def _order(row: tuple) -> ShiftCutOrder:
    book_id, show_id, bounds, policy, status, cut = row
    return ShiftCutOrder(
        book_id, show_id,
        {screen: tuple(pair) for screen, pair in json.loads(bounds).items()},
        policy, status, None if cut is None else dict(json.loads(cut)),
    )


class ShiftCutStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    @staticmethod
    def ensure_schema(db: sqlite3.Connection) -> None:
        db.execute('''
            CREATE TABLE IF NOT EXISTS shift_cuts (
                book_id TEXT PRIMARY KEY,
                show_id TEXT NOT NULL UNIQUE REFERENCES show_books(show_id),
                bounds TEXT NOT NULL,
                policy TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('open', 'sealed')),
                cut TEXT
            )
        ''')

    def find(self, book_id: str) -> ShiftCutOrder | None:
        row = self.db.execute(
            'SELECT book_id, show_id, bounds, policy, status, cut FROM shift_cuts '
            'WHERE book_id = ?', (book_id,)
        ).fetchone()
        return None if row is None else _order(row)

    def for_show(self, show_id: str) -> ShiftCutOrder | None:
        row = self.db.execute(
            'SELECT book_id, show_id, bounds, policy, status, cut FROM shift_cuts '
            'WHERE show_id = ?', (show_id,)
        ).fetchone()
        return None if row is None else _order(row)

    def create(self, order: ShiftCutOrder) -> ShiftCutOrder:
        self.db.execute(
            'INSERT INTO shift_cuts (book_id, show_id, bounds, policy, status, cut) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            (order.book_id, order.show_id, json.dumps(order.bounds), order.policy,
             order.status, None if order.cut is None else json.dumps(order.cut)),
        )
        return order

    def mark_sealed(self, book_id: str) -> None:
        changed = self.db.execute(
            "UPDATE shift_cuts SET status = 'sealed' WHERE book_id = ? AND status = 'open'",
            (book_id,),
        )
        if changed.rowcount != 1:
            raise RuntimeError('shift cut state changed')


def parse_bounds(raw: object) -> dict[str, tuple[int, int]]:
    if not isinstance(raw, dict) or set(raw) != set(SCREEN_POSITIONS):
        raise ValueError('invalid_bounds')
    bounds = {}
    for screen in SCREEN_POSITIONS:
        pair = raw[screen]
        if (not isinstance(pair, list) or len(pair) != 2
                or any(type(value) is not int for value in pair)
                or pair[0] < 1 or pair[1] < pair[0]):
            raise ValueError('invalid_bounds')
        bounds[screen] = (pair[0], pair[1])
    return bounds


def _same_shift(views: dict[str, int | None], main: int, aux: int) -> bool:
    return (views['main'] <= main) == (views['aux'] <= aux)


def choose_cut(bounds: dict[str, tuple[int, int]],
               captures_views: list[dict[str, int | None]]) -> dict[str, int] | None:
    # Main sequence is the first priority, aux the second: take the largest legal cut.
    best = None
    for main in range(bounds['main'][0], bounds['main'][1] + 1):
        for aux in range(bounds['aux'][0], bounds['aux'][1] + 1):
            if all(_same_shift(views, main, aux) for views in captures_views):
                if best is None or (main, aux) > (best['main'], best['aux']):
                    best = {'main': main, 'aux': aux}
    return best


def open_shift_cut(db: sqlite3.Connection, show_id: str, book_id: str,
                   raw_bounds: object) -> ShiftCutOrder:
    bounds = parse_bounds(raw_bounds)
    ShowBookStore(db).require(show_id)
    store = ShiftCutStore(db)
    existing = store.for_show(show_id)
    if existing is not None:
        if existing.book_id == book_id and existing.bounds == bounds:
            return existing
        raise FileExistsError('shift_cut_conflict')
    if store.find(book_id) is not None:
        raise FileExistsError('book_conflict')
    books = BookStore(db)
    if books.find(book_id) is not None:
        raise FileExistsError('book_conflict')
    if books.has_for_show(show_id):
        raise FileExistsError('shift_cut_conflict')
    screens = ScreenStore(db)
    sequences = {screen: screens.load(show_id, screen).sequence for screen in SCREEN_POSITIONS}
    for screen in SCREEN_POSITIONS:
        if bounds[screen][1] > sequences[screen]:
            raise FileExistsError('shift_cut_conflict')
    presses = PressStore(db)
    captures_views = []
    for record in CaptureStore(db).for_show(show_id):
        _, views = presses.load(record.press_id)
        if any(views.get(screen) is None for screen in SCREEN_POSITIONS):
            raise FileExistsError('shift_cut_conflict')
        captures_views.append(views)
    cut = choose_cut(bounds, captures_views)
    if cut is None:
        raise FileExistsError('shift_cut_conflict')
    return store.create(ShiftCutOrder(book_id, show_id, bounds, POLICY, 'open', cut))


def read_shift_cut(db: sqlite3.Connection, book_id: str) -> ShiftCutOrder:
    order = ShiftCutStore(db).find(book_id)
    if order is None:
        raise KeyError('unknown_shift_cut')
    return order


def check_first_press(db: sqlite3.Connection, show_id: str) -> None:
    order = ShiftCutStore(db).for_show(show_id)
    if order is None or order.cut is None:
        return
    screens = ScreenStore(db)
    views = {screen: screens.load(show_id, screen).sequence or None
             for screen in SCREEN_POSITIONS}
    if order.status == 'sealed':
        allowed = all(views[screen] is not None and views[screen] > order.cut[screen]
                      for screen in SCREEN_POSITIONS)
    else:
        allowed = (all(views[screen] is not None for screen in SCREEN_POSITIONS)
                   and _same_shift(views, order.cut['main'], order.cut['aux']))
    if not allowed:
        raise FileExistsError('shift_split')


def capture_is_old_shift(db: sqlite3.Connection, press_id: int, cut: dict[str, int]) -> bool:
    _, views = PressStore(db).load(press_id)
    sequence = views.get('main')
    return sequence is not None and sequence <= cut['main']
