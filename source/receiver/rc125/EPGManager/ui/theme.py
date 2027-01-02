# -*- coding: utf-8 -*-
"""EPGManager colours (rc112): dark glass over the live TV picture.

Enigma2 colours are #AARRGGBB; AA is how transparent it is (00 solid, FF
invisible). The page lets the channel show through a little, the texts stay
readable. White for what is fine, one peach accent for what needs the user and
red only for a failure; the state of a guide has its sign and colour.
"""
BG = "#330B0D12"; BG_HEX_INT = 0x330B0D12
HEADER = "#2414171D"; HEADER_HEX_INT = 0x2414171D
PANEL = HEADER; PANEL_HEX_INT = HEADER_HEX_INT
PANEL_ALT = "#24171A21"; PANEL_ALT_HEX_INT = 0x24171A21
PANEL_BLUE = "#241B1E26"; PANEL_BLUE_HEX_INT = 0x241B1E26
PANEL_AI = "#241B1E26"; PANEL_AI_HEX_INT = 0x241B1E26
PANEL_ROW = "#241B1E26"; PANEL_ROW_HEX_INT = 0x241B1E26
PANEL_ROW_ALT = "#24232730"; PANEL_ROW_ALT_HEX_INT = 0x24232730
PANEL_SELECTED = "#00474D59"; PANEL_SELECTED_HEX_INT = 0x00474D59
PANEL_DISABLED = "#2414171D"; PANEL_DISABLED_HEX_INT = 0x2414171D
NAV_PANEL = "#2414171D"; NAV_PANEL_HEX_INT = 0x2414171D
FOOTER_PANEL = "#330B0D12"; FOOTER_PANEL_HEX_INT = 0x330B0D12
CARD = "#001E2128"; CARD_HEX_INT = 0x001E2128
BADGE_BG = "#002B2F38"; BADGE_BG_HEX_INT = 0x002B2F38
NAV_ACTIVE = "#00474D59"; NAV_ACTIVE_HEX_INT = 0x00474D59
PROGRESS_TRACK = "#004A4F5A"; PROGRESS_TRACK_HEX_INT = 0x004A4F5A

# Smart Mapping uses a low-transparency dark layer because four large list
# panes are visible at once.  The active row is fully opaque for remote use.
GLASS_BG = "#330B0D12"
GLASS_PANEL = "#2414171D"
GLASS_RULE = "#10404A52"
GLASS_RULE_SOFT = "#18323B42"
GLASS_SELECTED = "#00474D59"


TEXT = "#F4F5F7"; TEXT_INT = 0xF4F5F7
MUTED_TEXT = "#D3D6DC"; MUTED_TEXT_INT = 0xD3D6DC
DIM_TEXT = "#B0B5BF"; DIM_TEXT_INT = 0xB0B5BF
WHITE = "#FFFFFF"; WHITE_INT = 0xFFFFFF
# rc96: header/footer lines are soft on every screen (was bright white).
RULE = "#4A4F5A"; RULE_INT = 0x4A4F5A
RULE_SOFT = "#30343D"; RULE_SOFT_INT = 0x30343D

ACCENT_PRIMARY = "#FFB199"; ACCENT_PRIMARY_INT = 0xFFB199
ACCENT_SECONDARY = "#FFB199"; ACCENT_SECONDARY_INT = 0xFFB199
STATUS_GREEN = "#F4F5F7"; STATUS_GREEN_INT = 0xF4F5F7
STATUS_YELLOW = "#FFB199"; STATUS_YELLOW_INT = 0xFFB199
STATUS_ORANGE = "#FFB199"; STATUS_ORANGE_INT = 0xFFB199
STATUS_VIOLET = "#D3D6DC"; STATUS_VIOLET_INT = 0xD3D6DC
STATUS_RED = "#FF8290"; STATUS_RED_INT = 0xFF8290
STATUS_GREY = "#B0B5BF"; STATUS_GREY_INT = 0xB0B5BF

# The state of the guide of a channel, always next to its sign.
GUIDE_GOOD, GUIDE_CHECK, GUIDE_NONE = "#6FDCA0", "#FFC857", "#FF5252"

CARD_RAILS = (STATUS_GREEN, ACCENT_SECONDARY, ACCENT_PRIMARY, STATUS_VIOLET,
              STATUS_YELLOW, STATUS_ORANGE, STATUS_RED)

# rc96: list selection.  The active column gets the strong highlight, the
# other columns keep a soft one so the user always sees what is selected.
LIST_SELECTED = "#00474D59"; LIST_SELECTED_INT = 0x00474D59
LIST_SELECTED_IDLE = "#002E323B"; LIST_SELECTED_IDLE_INT = 0x002E323B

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
