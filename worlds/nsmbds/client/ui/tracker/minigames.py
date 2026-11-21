"""Compact Minigames list with expandable results and check goals."""

from __future__ import annotations

from kivy.graphics import Color, Line, Rectangle
from kivy.metrics import dp
from kivy.uix.button import Button
from kivy.utils import escape_markup
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.label import MDLabel
from kivymd.uix.scrollview import MDScrollView

from ....data.minigames import MINIGAME_CATEGORIES
from .minigames_state import MinigameSnapshot, MinigameView, build_minigame_snapshot

GREY = "A6ABB4"
GREEN = "8EBF96"
RED = "E08B8B"
LOCKED_COLOR = "FF6B6B"
UNLOCKED_COLOR = "72D572"
ACCESS_WIDTH = 88
CHECK_WIDTH = 44
HELP_WIDTH = 56


def _text(text: str = "", *, size: int = 12, halign: str = "left") -> MDLabel:
    label = MDLabel(
        text=text,
        markup=True,
        adaptive_height=True,
        size_hint_y=None,
        height=0,  # Empty labels must not retain Kivy's default 100px height.
        halign=halign,
        valign="top",
        theme_font_size="Custom",
        font_size=f"{size}sp",
        theme_text_color="Custom",
    )
    label.text_color = label.theme_cls.onSurfaceColor
    label.bind(width=lambda widget, width: setattr(widget, "text_size", (max(0, width), None)))
    return label


def _rule(*, strong: bool = False) -> MDBoxLayout:
    return MDBoxLayout(size_hint_y=None, height=dp(1), md_bg_color=(0.60, 0.63, 0.68, 0.36 if strong else 0.18))


class _TextButton(Button):
    """Plain text action with a quiet outline and visible pressed state."""

    def __init__(self, **kwargs):
        super().__init__(
            size_hint_y=None,
            height=dp(26),
            font_size="12sp",
            background_normal="",
            background_down="",
            background_color=(0, 0, 0, 0),
            color=(0.82, 0.84, 0.87, 1),
            **kwargs,
        )
        with self.canvas.before:
            self._fill_color = Color(0.65, 0.68, 0.72, 0)
            self._fill = Rectangle()
            self._border_color = Color(0.60, 0.63, 0.68, 0.40)
            self._border = Line(width=dp(0.5))
        self.bind(pos=self._draw_frame, size=self._draw_frame, state=self._draw_frame, disabled=self._draw_frame)
        self._draw_frame()

    def _draw_frame(self, *_args):
        self._fill_color.a = 0.12 if self.state == "down" and not self.disabled else 0
        self._border_color.a = 0.16 if self.disabled else 0.65 if self.state == "down" else 0.40
        self._fill.pos, self._fill.size = self.pos, self.size
        self._border.rectangle = (
            self.x + dp(0.5),
            self.y + dp(0.5),
            max(0, self.width - dp(1)),
            max(0, self.height - dp(1)),
        )


def _button(text: str, callback) -> Button:
    button = _TextButton(text=text)
    button.bind(on_release=callback)
    return button


def _summary_row(name, access, progress, action, *, header: bool = False) -> MDBoxLayout:
    row = MDBoxLayout(
        orientation="horizontal", adaptive_height=True, spacing=dp(6), padding=(0, dp(3 if header else 5))
    )
    name.size_hint_x = 1
    for index, (widget, width) in enumerate(
        ((name, None), (access, ACCESS_WIDTH), (progress, CHECK_WIDTH), (action, HELP_WIDTH))
    ):
        if index:
            row.add_widget(MDBoxLayout(size_hint_x=None, width=dp(1), md_bg_color=(0.60, 0.63, 0.68, 0.16)))
        if width is not None:
            widget.size_hint_x = None
            widget.width = dp(width)
        widget.pos_hint = {"center_y": 0.5}
        row.add_widget(widget)
    return row


def _column_header() -> MDBoxLayout:
    return _summary_row(
        *(_text(f"[color={GREY}]{title}[/color]", size=11) for title in ("Game", "Status", "Checks", "")), header=True
    )


class _GameRow(MDBoxLayout):
    def __init__(self, game: MinigameView, **kwargs):
        super().__init__(orientation="vertical", adaptive_height=True, spacing=0, **kwargs)
        self.game = game
        self._expanded = False
        self.name = _text(size=13)
        self.access = _text(size=11)
        self.progress = _text(size=12)
        self.details_button = _button("Details", self._toggle_details)
        self.main = _summary_row(self.name, self.access, self.progress, self.details_button)
        self.add_widget(self.main)
        self.details = _text(size=12)
        self.help = MDBoxLayout(orientation="vertical", adaptive_height=True, padding=(dp(6), dp(4), dp(6), dp(8)))
        self.help.add_widget(self.details)
        self.bottom_rule = _rule()
        self.add_widget(self.bottom_rule)
        self.update(game)

    def _toggle_details(self, *_args) -> None:
        self._expanded = not self._expanded
        if self._expanded:
            self._update_details()
            self.add_widget(self.help, index=1)
        else:
            self.remove_widget(self.help)
            self.details.text = ""
        self.details_button.text = "Hide" if self._expanded else "Details"

    def _update_details(self) -> None:
        game = self.game
        states = {
            "checked": "Checked",
            "submitted": "Sent",
            "earned": "Earned - pending",
            "open": "Open",
            "locked": "Locked",
        }
        goals = []
        for check in game.medals:
            if check.state == "inactive":
                continue
            color = GREEN if check.state == "checked" else LOCKED_COLOR if check.state == "locked" else GREY
            state = f"[b]{states[check.state]}[/b]" if check.state == "locked" else states[check.state]
            goals.append(
                f"[b]{escape_markup(check.name)}[/b]  {escape_markup(check.goal)}"
                f"  [color={color}]{state}[/color]"
            )
        best = escape_markup(game.best) if game.best != "No result yet" else "-"
        self.details.text = f"[b]{game.best_label}[/b]  {best}\n" + "\n".join(goals)

    def update(self, game: MinigameView) -> None:
        self.game = game
        self.name.text = f"[color={GREY}]{game.menu_position}.[/color] [b]{escape_markup(game.name)}[/b]"
        access = "Syncing" if game.access == "Checking Pass" else game.access
        if game.pass_received and "waiting for ROM sync" in game.access_detail:
            access = "Sync pending"
        color = {"Locked": LOCKED_COLOR, "Unlocked": UNLOCKED_COLOR}.get(access, GREY)
        self.access.text = f"[color={color}][b]{escape_markup(access)}[/b][/color]"
        self.progress.text = f"[color={GREEN if game.complete else GREY}]{game.checked}/{game.total}[/color]"
        if self._expanded:
            self._update_details()


class NSMBDSMinigamePanel(MDBoxLayout):
    """A fixed compact layout; resizing never rebuilds games or categories."""

    def __init__(self, ctx, **kwargs):
        super().__init__(orientation="vertical", padding=dp(8), spacing=dp(4), **kwargs)
        self.ctx = ctx
        self._snapshot: MinigameSnapshot | None = None
        self._rows: dict[str, _GameRow] = {}
        self._game_keys: tuple[str, ...] | None = None
        self._groups = []
        self._column_headers = []
        self._category_headings = {}
        heading = MDBoxLayout(orientation="horizontal", adaptive_height=True, spacing=dp(8))
        heading.add_widget(_text("[b]Minigames[/b]", size=14))
        self.summary = _text(size=11, halign="right")
        heading.add_widget(self.summary)
        self.add_widget(heading)
        self.status = _text(size=11)
        self.scroll = MDScrollView(do_scroll_x=False)
        self.content = MDBoxLayout(
            orientation="vertical", adaptive_height=True, spacing=0, padding=(0, 0, dp(4), dp(6))
        )
        self.scroll.add_widget(self.content)
        self.add_widget(self.scroll)
        self.refresh()

    def refresh(self, *_args, force: bool = False) -> None:
        snapshot = build_minigame_snapshot(self.ctx)
        if not force and snapshot == self._snapshot:
            return
        self._snapshot = snapshot
        self.summary.text = (
            f"[color={GREY}]{snapshot.checked}/{snapshot.total} checks[/color]"
            if snapshot.games
            else ""
        )
        if not snapshot.status or snapshot.tone == "ready":
            self.status.text = ""
        else:
            self.status.text = (
                f"[color={RED if snapshot.tone == 'error' else GREY}]{escape_markup(snapshot.status)} - "
                f"{escape_markup(snapshot.detail)}[/color]"
            )
        if self.status.text and self.status.parent is None:
            self.add_widget(self.status, index=1)
        elif not self.status.text and self.status.parent is self:
            self.remove_widget(self.status)
        for game in snapshot.games:
            row = self._rows.get(game.key)
            if row is None:
                self._rows[game.key] = _GameRow(game)
            elif row.game != game:
                row.update(game)
        selected = {game.key for game in snapshot.games}
        self._rows = {key: row for key, row in self._rows.items() if key in selected}
        self._render_games(force=force or not snapshot.games)

    def _render_games(self, *, force: bool = False) -> None:
        snapshot = self._snapshot
        if snapshot is None:
            return
        games = snapshot.games

        def category_text(category):
            category_games = [game for game in games if game.category == category]
            return (
                f"[b]{category}[/b]  [color={GREY}]"
                f"{sum(game.checked for game in category_games)}/{sum(game.total for game in category_games)} checks[/color]"
            )

        for category, heading in self._category_headings.items():
            heading.text = category_text(category)
        keys = tuple(game.key for game in games)
        if not force and keys == self._game_keys:
            return
        self._game_keys = keys
        for group in self._groups:
            group.clear_widgets()
        self.content.clear_widgets()
        self._groups.clear()
        self._column_headers.clear()
        self._category_headings.clear()
        if not games:
            if not snapshot.status and snapshot.detail:
                self.content.add_widget(_text(escape_markup(snapshot.detail), size=13))
            return
        header = _column_header()
        self._column_headers.append(header)
        self.content.add_widget(header)
        for category in MINIGAME_CATEGORIES:
            category_games = [game for game in games if game.category == category]
            if not category_games:
                continue
            heading = _text(category_text(category), size=12)
            heading_box = MDBoxLayout(
                orientation="vertical", adaptive_height=True, padding=(0, dp(6), 0, 0), spacing=dp(3)
            )
            heading_box.add_widget(heading)
            heading_box.add_widget(_rule(strong=True))
            self._category_headings[category] = heading
            self.content.add_widget(heading_box)
            group = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=0)
            for game in category_games:
                group.add_widget(self._rows[game.key])
            self._groups.append(group)
            self.content.add_widget(group)
