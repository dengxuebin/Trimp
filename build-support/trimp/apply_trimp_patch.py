#!/usr/bin/env python3
"""Apply the pinned Trimp portable_standard patch to a clean sniplite checkout."""
from __future__ import annotations
import argparse
import shutil
import sys
from pathlib import Path

BASE_COMMIT = "7f5091422ee90d7b1c79917d38185f585f0d0da8"

def replace(root: Path, rel: str, old: str, new: str, expected: int) -> None:
    path = root / rel
    if not path.is_file():
        raise FileNotFoundError(f"Required upstream file missing: {rel}")
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    if count == 0 and new in text:
        return
    if count != expected:
        raise RuntimeError(f"{rel}: expected {expected} occurrence(s), found {count}: {old[:90]!r}")
    backup = path.with_suffix(path.suffix + ".trimp-upstream.bak")
    if not backup.exists():
        shutil.copy2(path, backup)
    path.write_text(text.replace(old, new), encoding="utf-8", newline="")

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("source", type=Path)
    root = ap.parse_args().source.resolve()
    if not (root / "build.zig").is_file() or not (root / "src/version.zig").is_file():
        print("Not a sniplite source tree", file=sys.stderr)
        return 2
    build = (root / "build.zig").read_text(encoding="utf-8")
    if "const Edition = enum { installer, portable_full, portable_standard, portable_extreme };" not in build:
        print("Pinned sniplite build graph changed; refusing unsafe patch", file=sys.stderr)
        return 3

    patches = [
      ("build.zig", ".ocr = edition == .installer or edition == .portable_full,", ".ocr = edition == .installer or edition == .portable_full or edition == .portable_standard,", 1),
      ("build.zig", 'const file = if (edition == .installer) "sniplite.exe" else b.fmt("sniplite_{s}_{s}.exe", .{ version.number, @tagName(edition) });', 'const file = if (edition == .installer) "sniplite.exe" else if (edition == .portable_standard) b.fmt("trimp_{s}_portable_standard.exe", .{version.number}) else b.fmt("sniplite_{s}_{s}.exe", .{ version.number, @tagName(edition) });', 1),
      ("build.zig", 'const app = b.addExecutable(.{\n        .name = "sniplite",', 'const app = b.addExecutable(.{\n        .name = if (edition == .portable_standard) "trimp" else "sniplite",', 1),
      ("build.zig", 'if (edition == .installer) "sniplite" else b.fmt("sniplite {s}", .{@tagName(edition)})', 'switch (edition) { .portable_standard => "Trimp", .installer => "sniplite", else => b.fmt("sniplite {s}", .{@tagName(edition)}) }', 1),
      ("src/version.zig", "pub const major = 2;", "pub const major = 0;", 1),
      ("src/version.zig", "pub const minor = 0;", "pub const minor = 3;", 1),
      ("src/version.zig", 'pub const number = if (patch == 0) std.fmt.comptimePrint("{d}.{d}", .{ major, minor }) else std.fmt.comptimePrint("{d}.{d}.{d}", .{ major, minor, patch });', 'pub const number = std.fmt.comptimePrint("{d}.{d}.{d}", .{ major, minor, patch });', 1),
      ("src/core/config.zig", 'pub const product = "sniplite " ++ version;', 'pub const product = "Trimp " ++ version;', 1),
      ("src/core/config.zig", "ocr_engine: u8 = 0,", "ocr_engine: u8 = 1,", 1),
      ("src/core/config.zig", 'const prefix = if (rule < 2) "sniplite_"', 'const prefix = if (rule < 2) "trimp_"', 1),
      ("src/platform/windows/win_config.c", "sniplite.ini", "trimp.ini", 9),
      ("src/platform/windows/win_config.c", r"\\sniplite", r"\\Trimp", 2),
      ("src/platform/windows/win_config.c", "sniplite-next.path", "trimp-next.path", 2),
      ("src/platform/windows/win_config.c", "sniplite-next.ini", "trimp-next.ini", 1),
      ("src/platform/windows/win_main.c", 'L"sniplite"', 'L"Trimp"', 3),
      ("src/platform/windows/win_main.c", "sniplite_next", "trimp_next", 1),
      ("src/platform/windows/win_main.c", "sniplite-next", "trimp", 2),
      ("src/platform/windows/win_main.c", "sniplite.lnk", "trimp.lnk", 2),
      ("src/platform/windows/win_preferences.c", 'L"sniplite"', 'L"Trimp"', 1),
      ("src/platform/windows/win_preferences.c", "sniplite_next.prefs", "trimp.prefs", 1),
      ("src/platform/windows/win_http.c", 'WinHttpOpen(L"sniplite"', 'WinHttpOpen(L"Trimp"', 2),
      ("src/platform/windows/sniplite.rc", 'CAPTION "sniplite"', 'CAPTION "Trimp"', 1),
      ("src/platform/windows/sniplite.rc", 'VALUE "ProductName", "sniplite"', 'VALUE "ProductName", "Trimp"', 1),
    ]
    for rel, old, new, n in patches:
        replace(root, rel, old, new, n)

    core = root / "src/core/labels.tsv"
    old = core.read_text(encoding="utf-8")
    updated = old.replace("sniplite.ini", "trimp.ini")
    rows = []
    for row in updated.splitlines(keepends=True):
        if row.split("\t", 1)[0] == "hotkey_priority_hint":
            row = row.replace("sniplite", "Trimp")
        rows.append(row)
    result = "".join(rows)
    if result != old:
        backup = core.with_suffix(core.suffix + ".trimp-upstream.bak")
        if not backup.exists(): shutil.copy2(core, backup)
        core.write_text(result, encoding="utf-8", newline="")

    win = root / "src/platform/windows/labels.tsv"
    old = win.read_text(encoding="utf-8")
    rows = []
    for row in old.splitlines(keepends=True):
        if "\t" in row:
            key, values = row.split("\t", 1)
            if key in ("sniplite Preferences", "Invalid arguments. Run sniplite --help."):
                values = values.replace("sniplite", "Trimp")
                row = key + "\t" + values
        rows.append(row)
    result = "".join(rows)
    if result != old:
        backup = win.with_suffix(win.suffix + ".trimp-upstream.bak")
        if not backup.exists(): shutil.copy2(win, backup)
        win.write_text(result, encoding="utf-8", newline="")

    # Copy Trimp-only UI, config, and Windows GGUF OCR integration over the
    # pristine pinned sniplite source after its portable_standard branding patch.
    overlays = (
        "include/snip_core.h",
        "src/core/config.zig",
        "src/core/ini.zig",
        "src/core/labels.tsv",
        "src/edition_test.zig",
        "src/capture/ocr_http.zig",
        "src/main.zig",
        "src/record_controls_test.zig",
        "src/ui/views/preferences.zig",
        "src/platform/windows/win_platform.h",
        "src/platform/windows/win_offline.c",
        "src/platform/windows/win_ocr.c",
        "src/platform/windows/ocr/online.h",
        "src/platform/windows/win_preferences.c",
    )
    overlay_root = Path(__file__).resolve().parent / "overlay"
    for rel in overlays:
        source = overlay_root / rel
        destination = root / rel
        if not source.is_file() or not destination.is_file():
            raise FileNotFoundError(f"Missing Trimp overlay source or destination: {rel}")
        shutil.copy2(source, destination)

    # Give Trimp a dedicated OCR toolbar layout while keeping upstream behavior
    # unchanged for every other edition. The task byte reuses the existing ABI
    # reserved byte and is copied into each asynchronous OCR request.
    # Give table OCR its own editor action/shortcut. on_key() resolves
    # toolbar buttons by EditorAction; reusing .ocr selects the text button first.
    action_patches = [
      ("src/core/action.zig", "    lens,\n    color,\n};", "    lens,\n    color,\n    ocr_table,\n};", 1),
      ("src/core/action.zig", '"rect", "ellipse", "line", "arrow", "pen",      "marker", "mosaic", "text", "number", "spotlight", "magnify", "color",', '"rect", "ellipse", "line", "arrow", "pen",      "marker", "mosaic", "text", "number", "spotlight", "magnify", "color", "ocr_table",', 1),
      ("src/core/action.zig", "    ctrl('7'),       ctrl('8'),       ctrl('9'), .{},       .{},             .{ .key = 'C' },", "    ctrl('7'),       ctrl('8'),       ctrl('9'), .{},       .{},             .{ .key = 'C' }, ctrl_shift('O'),", 1),
      ("src/core/action.zig", "pub fn editor_available(index: usize) bool {\n    if (index >= EDITOR_COUNT) return false;\n    return switch (@as(EditorAction, @fromBackingInt(@intCast(index + 1)))) {\n        .record, .gif => features.record,\n        .ocr, .ocr_copy => features.ocr,", "pub fn editor_available(index: usize) bool {\n    if (index >= EDITOR_COUNT) return false;\n    return switch (@as(EditorAction, @fromBackingInt(@intCast(index + 1)))) {\n        .record, .gif => features.record,\n        .ocr, .ocr_copy, .ocr_table => features.ocr,", 1),
      ("src/core/action.zig", "    return .none;\n}\n\n// Every global binding must have a destination.", "    return .none;\n}\n\ntest \"table OCR uses a distinct Ctrl+Shift+O editor binding\" {\n    const event = types.KeyEvent{ .key = .o, .modifiers = types.MOD_CTRL | types.MOD_SHIFT, .is_down = true, .virtual_key = 'O' };\n    try std.testing.expectEqual(EditorAction.ocr_table, editor_binding(&DEFAULT_EDITOR_KEYS, &event));\n    const text_event = types.KeyEvent{ .key = .o, .modifiers = types.MOD_CTRL, .is_down = true, .virtual_key = 'O' };\n    try std.testing.expectEqual(EditorAction.ocr, editor_binding(&DEFAULT_EDITOR_KEYS, &text_event));\n}\n\n// Every global binding must have a destination.", 1),
      ("src/core/i18n.zig", "            .ocr_copy => self.tr(.recognize_and_copy),", "            .ocr_copy => self.tr(.recognize_and_copy),\n            .ocr_table => self.tr(.trimp_task_table),", 1),
    ]
    for rel, old, new, n in action_patches:
        replace(root, rel, old, new, n)

    toolbar_patches = [
      ("src/ui/views/capture_bar.zig", "    action_ocr,\n    action_ocr_copy,", "    action_ocr,\n    action_ocr_table,\n    action_ocr_copy,", 1),
      ("src/ui/views/capture_bar.zig", "    .undo, .redo, .long,    .ocr,  .ocr_copy, .record, .pin,    .save,   .none, .copy,", "    .undo, .redo, .long,    .ocr,  .ocr_table, .ocr_copy, .record, .pin,    .save,   .none, .copy,", 1),
      ("src/ui/views/capture_bar.zig", "            .action_ocr, .action_ocr_copy => ocr and @import(\"features\").ocr,", "            .action_ocr, .action_ocr_table, .action_ocr_copy => ocr and @import(\"features\").ocr,", 1),
      ("src/ui/views/capture_bar.zig", "    show_ocr: bool = true,\n    pin_edit: bool = false,", "    show_ocr: bool = true,\n    trimp_vl: bool = false,\n    pin_edit: bool = false,", 1),
      ("src/ui/views/capture_bar.zig", "            .tool_star => l.tr(.star),\n            .action_pin => l.tr(.pin_to_the_screen),", "            .tool_star => l.tr(.star),\n            .action_ocr_table => l.tr(.trimp_task_table),\n            .action_ocr_copy => if (cfg.ocr_engine == 7) l.tr(.trimp_task_formula) else l.editor_name(action),\n            .action_pin => l.tr(.pin_to_the_screen),", 1),
      ("src/ui/views/capture_bar.zig", "        .action_ocr => .ocr,\n        .action_ocr_copy => .ocr_copy,", "        .action_ocr => .ocr,\n        .action_ocr_table => .ocr,\n        .action_ocr_copy => .ocr_copy,", 1),
      ("src/ui/views/capture_bar.zig", "    commands: [11]ToolbarButtonId = @splat(.none),", "    commands: [12]ToolbarButtonId = @splat(.none),", 1),
      ("src/ui/views/capture_bar.zig", "    buttons: [18]ToolbarButtonId = @splat(.none),\n    button_rects: [18]Rect = @splat(.{}),", "    buttons: [19]ToolbarButtonId = @splat(.none),\n    button_rects: [19]Rect = @splat(.{}),", 1),
      ("src/ui/views/capture_bar.zig", "pub fn decimal_digit(vk: u32) ?u32 {", "pub fn button_visible(id: ToolbarButtonId, state: PropBarState) bool {\n    return switch (id) {\n        .action_ocr_table => state.trimp_vl and Actions.visible(id, state.pin_edit, state.show_ocr),\n        else => Actions.visible(id, state.pin_edit, state.show_ocr),\n    };\n}\n\npub fn decimal_digit(vk: u32) ?u32 {", 1),
      ("src/ui/views/capture_bar.zig", "    const action = button_keys[@backingInt(id)];\n    const locale = Locale{ .language = cfg.active_language() };\n    const h = r.height();", "    const action = button_keys[@backingInt(id)];\n    const locale = Locale{ .language = cfg.active_language() };\n    const name: []const u8 = if (cfg.ocr_engine == 7) switch (id) {\n        .action_ocr_table => locale.tr(.trimp_task_table),\n        .action_ocr_copy => locale.tr(.trimp_task_formula),\n        else => locale.editor_name(action),\n    } else locale.editor_name(action);\n    const h = r.height();", 1),
      ("src/ui/views/capture_bar.zig", "    for ([_][]const u8{ locale.editor_name(action), cfg.editor_label(action, &buf) }, 0..) |text, i| {", "    for ([_][]const u8{ name, cfg.editor_label(action, &buf) }, 0..) |text, i| {", 1),
      ("src/ui/views/capture_bar.zig", "        const count: i32 = 14 + @as(i32, @intFromBool(Actions.visible(.action_long, state.pin_edit, state.show_ocr))) +\n            @as(i32, @intFromBool(Actions.visible(.action_rec, state.pin_edit, state.show_ocr))) +\n            2 * @as(i32, @intFromBool(Actions.visible(.action_ocr, state.pin_edit, state.show_ocr)));", "        const ocr_count: i32 = if (!state.show_ocr or !@import(\"features\").ocr) 0 else if (state.trimp_vl) 3 else 2;\n        const count: i32 = 14 + @as(i32, @intFromBool(Actions.visible(.action_long, state.pin_edit, state.show_ocr))) +\n            @as(i32, @intFromBool(Actions.visible(.action_rec, state.pin_edit, state.show_ocr))) + ocr_count;", 1),
      ("src/ui/views/capture_bar.zig", "            .action_ocr,                     .action_ocr_copy,                              .action_pin,", "            .action_ocr,                     .action_ocr_table,                            .action_ocr_copy,\n            .action_pin,", 1),
      ("src/ui/views/capture_bar.zig", "            if (!Actions.visible(id, state.pin_edit, state.show_ocr)) continue;", "            if (!button_visible(id, state)) continue;", 1),
      ("src/ui/views/capture_bar.zig", "            .action_redo,  .action_ocr, .action_ocr_copy, .action_long, .action_rec,", "            .action_redo,  .action_ocr, .action_ocr_table, .action_ocr_copy, .action_long, .action_rec,", 1),
      ("src/ui/views/capture_bar.zig", "            if (!Actions.visible(id, state.pin_edit, state.show_ocr) or !actions.enabled(id)) continue;", "            if (!button_visible(id, state) or !actions.enabled(id)) continue;", 1),
      ("src/capture/session.zig", "    modules: struct { ocr: bool = false } = .{},", "    modules: struct { ocr: bool = false } = .{},\n    // 0=text, 1=table, 2=formula; 0xff uses the configured default task.\n    vl_ocr_task: u8 = 0xff,", 1),
      ("src/capture/session.zig", "    pub fn has_ocr(self: *const OverlaySession) bool {\n        return @import(\"features\").ocr and self.modules.ocr and self.cfg.ocr_enabled and self.platform.ocr_recognize_async != null;\n    }", "    pub fn has_ocr(self: *const OverlaySession) bool {\n        return @import(\"features\").ocr and self.modules.ocr and self.cfg.ocr_enabled and self.platform.ocr_recognize_async != null;\n    }\n\n    pub fn ocr_task(self: *const OverlaySession) u8 {\n        if (self.vl_ocr_task <= 2) return self.vl_ocr_task;\n        return if (self.cfg.ocr_accurate) 2 else 1;\n    }", 1),
      ("src/capture/session.zig", "                    .show_ocr = self.has_ocr(),", "                    .show_ocr = self.has_ocr(),\n                    .trimp_vl = self.cfg.ocr_engine == 7,", 1),
      ("src/capture/session.zig", "            .tool = self.active_tool,\n            .groups = self.groups,\n            .pin_edit = self.pin_edit,\n            .show_ocr = self.has_ocr(),", "            .tool = self.active_tool,\n            .groups = self.groups,\n            .pin_edit = self.pin_edit,\n            .show_ocr = self.has_ocr(),\n            .trimp_vl = self.cfg.ocr_engine == 7,", 1),
      ("src/capture/session.zig", "            .action_ocr => self.run_selection(.ocr_show),\n            .action_ocr_copy => self.run_selection(.ocr_copy),", "            .action_ocr => {\n                self.vl_ocr_task = 0;\n                self.run_selection(.ocr_show);\n            },\n            .action_ocr_table => {\n                self.vl_ocr_task = 1;\n                self.run_selection(.ocr_show);\n            },\n            .action_ocr_copy => {\n                if (self.cfg.ocr_engine == 7) {\n                    self.vl_ocr_task = 2;\n                    self.run_selection(.ocr_show);\n                } else self.run_selection(.ocr_copy);\n            },", 1),
      ("src/capture/session.zig", "        self.emit(.end, 0);\n        self.phase = .idle;\n        self.intent = .edit;", "        self.emit(.end, 0);\n        self.phase = .idle;\n        self.vl_ocr_task = 0xff;\n        self.intent = .edit;", 1),
    ]
    for rel, old, new, n in toolbar_patches:
        replace(root, rel, old, new, n)

    # Trimp 0.3.0 uses one Ctrl+O recognition action. The other legacy text-copy
    # and manual table/formula actions are hidden and their shortcuts disabled.
    auto_patches = [
      ("src/core/action.zig",
       "        .ocr, .ocr_copy => features.ocr,",
       "        .ocr => features.ocr,\n        .ocr_copy => false,", 1),
      ("src/core/action.zig",
       "        .ocr, .ocr_copy, .ocr_table => features.ocr,",
       "        .ocr => features.ocr,\n        .ocr_copy, .ocr_table => false,", 1),
      ("src/core/action.zig",
       '    "F4",\n    "Shift+F4",',
       '    "F4",\n    "None",', 1),
      ("src/core/action.zig",
       "ctrl('C'),       ctrl('S'),       ctrl('T'), ctrl('O'), ctrl_shift('C'), ctrl('L'),",
       "ctrl('C'),       ctrl('S'),       ctrl('T'), ctrl('O'), .{},             ctrl('L'),", 1),
      ("src/core/action.zig",
       "ctrl('7'),       ctrl('8'),       ctrl('9'), .{},       .{},             .{ .key = 'C' }, ctrl_shift('O'),",
       "ctrl('7'),       ctrl('8'),       ctrl('9'), .{},       .{},             .{ .key = 'C' }, .{},", 1),
      ("src/ui/views/capture_bar.zig",
       "pub fn button_visible(id: ToolbarButtonId, state: PropBarState) bool {\n    return switch (id) {\n        .action_ocr_table => state.trimp_vl and Actions.visible(id, state.pin_edit, state.show_ocr),\n        else => Actions.visible(id, state.pin_edit, state.show_ocr),\n    };\n}",
       "pub fn button_visible(id: ToolbarButtonId, state: PropBarState) bool {\n    return switch (id) {\n        .action_ocr_table, .action_ocr_copy => false,\n        else => Actions.visible(id, state.pin_edit, state.show_ocr),\n    };\n}", 1),
      ("src/ui/views/capture_bar.zig",
       "const ocr_count: i32 = if (!state.show_ocr or !@import(\"features\").ocr) 0 else if (state.trimp_vl) 3 else 2;",
       "const ocr_count: i32 = if (!state.show_ocr or !@import(\"features\").ocr) 0 else 1;", 1),
    ]
    for rel, old, new, n in auto_patches:
        replace(root, rel, old, new, n)

    (root / ".trimp-patched").write_text(BASE_COMMIT + "\\nTrimp portable_standard 0.3.0\\n", encoding="ascii")
    print("Trimp portable_standard source patch applied.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
