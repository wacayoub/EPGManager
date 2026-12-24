# -*- coding: utf-8 -*-
"""EPGManager Cinema colours (rc100): near-black page, plum highlights, peach accent.

Enigma2 colours use #AARRGGBB where AA is the transparency level
(00 opaque, FF fully transparent).  The rc53 palette keeps the current TV service only faintly visible behind
EPGManager.  Large surfaces are now much more opaque, while lists, cards and
the active selection keep strong contrast for real-TV viewing distance.
"""
BG = "#000A0A12"; BG_HEX_INT = 0x000A0A12
HEADER = "#0013101C"; HEADER_HEX_INT = 0x0013101C
PANEL = HEADER; PANEL_HEX_INT = HEADER_HEX_INT
PANEL_ALT = "#0016121F"; PANEL_ALT_HEX_INT = 0x0016121F
PANEL_BLUE = "#00191426"; PANEL_BLUE_HEX_INT = 0x00191426
PANEL_AI = "#00191426"; PANEL_AI_HEX_INT = 0x00191426
PANEL_ROW = "#001A1526"; PANEL_ROW_HEX_INT = 0x001A1526
PANEL_ROW_ALT = "#00201A2E"; PANEL_ROW_ALT_HEX_INT = 0x00201A2E
PANEL_SELECTED = "#007A2B52"; PANEL_SELECTED_HEX_INT = 0x007A2B52
PANEL_DISABLED = "#0014111C"; PANEL_DISABLED_HEX_INT = 0x0014111C
NAV_PANEL = "#0013101C"; NAV_PANEL_HEX_INT = 0x0013101C
FOOTER_PANEL = "#000E0B16"; FOOTER_PANEL_HEX_INT = 0x000E0B16
CARD = "#001C1727"; CARD_HEX_INT = 0x001C1727
BADGE_BG = "#002B2238"; BADGE_BG_HEX_INT = 0x002B2238
NAV_ACTIVE = "#007A2B52"; NAV_ACTIVE_HEX_INT = 0x007A2B52
PROGRESS_TRACK = "#00332A40"; PROGRESS_TRACK_HEX_INT = 0x00332A40

# Smart Mapping uses a low-transparency dark layer because four large list
# panes are visible at once.  The active row is fully opaque for remote use.
GLASS_BG = "#000A0A12"
GLASS_PANEL = "#00171221"
GLASS_RULE = "#10404A52"
GLASS_RULE_SOFT = "#18323B42"
GLASS_SELECTED = "#007A2B52"


TEXT = "#F7F1F6"; TEXT_INT = 0xF7F1F6
MUTED_TEXT = "#DACDD8"; MUTED_TEXT_INT = 0xDACDD8
DIM_TEXT = "#BBAEBC"; DIM_TEXT_INT = 0xBBAEBC
WHITE = "#FFFFFF"; WHITE_INT = 0xFFFFFF
# rc96: header/footer lines are soft on every screen (was bright white).
RULE = "#4A3350"; RULE_INT = 0x4A3350
RULE_SOFT = "#2F2239"; RULE_SOFT_INT = 0x2F2239

ACCENT_PRIMARY = "#FFB199"; ACCENT_PRIMARY_INT = 0xFFB199
ACCENT_SECONDARY = "#FFC9B8"; ACCENT_SECONDARY_INT = 0xFFC9B8
STATUS_GREEN = "#7FE3B0"; STATUS_GREEN_INT = 0x7FE3B0
STATUS_YELLOW = "#FFD166"; STATUS_YELLOW_INT = 0xFFD166
STATUS_ORANGE = "#FFAE70"; STATUS_ORANGE_INT = 0xFFAE70
STATUS_VIOLET = "#8A63FF"; STATUS_VIOLET_INT = 0x8A63FF
STATUS_RED = "#FF8290"; STATUS_RED_INT = 0xFF8290
STATUS_GREY = "#A99CB0"; STATUS_GREY_INT = 0xA99CB0

CARD_RAILS = (STATUS_GREEN, ACCENT_SECONDARY, ACCENT_PRIMARY, STATUS_VIOLET,
              STATUS_YELLOW, STATUS_ORANGE, STATUS_RED)

# rc96: list selection.  The active column gets the strong highlight, the
# other columns keep a soft one so the user always sees what is selected.
LIST_SELECTED = "#008C3160"; LIST_SELECTED_INT = 0x8C3160
LIST_SELECTED_IDLE = "#00372340"; LIST_SELECTED_IDLE_INT = 0x372340

BTN_RED = "#D94B5A"
BTN_GREEN = "#18A77B"
BTN_YELLOW = "#C7A12E"
BTN_BLUE = "#14879A"
BTN_TEXT = "#FFFFFF"


def _bold_font():
    """Name of a bold face, or "Regular" when the image has none."""
    try:
        import os
        from enigma import addFont
        for path in ("/usr/share/fonts/Roboto-Bold.ttf", "/usr/share/fonts/LiberationSans-Bold.ttf",
                     "/usr/share/fonts/DejaVuSans-Bold.ttf"):
            if os.path.isfile(path):
                addFont(path, "EPGMHeading", 100, False)
                return "EPGMHeading"
    except Exception:
        pass
    return "Regular"


HEADING = _bold_font()


def key_bar_skin(name, x, y, width, height, color, font_size=28):
    rail_w = 7
    gap = 15
    return (
        '<widget name="%s_bar" position="%d,%d" size="%d,%d" backgroundColor="%s" />\n'
        '        <widget name="%s" position="%d,%d" size="%d,%d" font="Regular;%d" '
        'foregroundColor="%s" backgroundColor="%s" transparent="0" valign="center" />\n'
    ) % (name, x, y, rail_w, height, color,
         name, x + rail_w + gap, y, max(1, width - rail_w - gap), height,
         font_size, TEXT, FOOTER_PANEL)
