#!/usr/bin/env python3
from __future__ import annotations

from nicegui import ui
from data import get_end_device_list, get_mirror_usage_point_list

with ui.row():
    for mup in get_mirror_usage_point_list().MirrorUsagePoint:
        with ui.card():
            ui.label(mup.description)
            ui.label(mup.mRID)
ui.run(port=8080)