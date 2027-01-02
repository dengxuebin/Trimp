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
      ("src/version.zig", "pub const patch = 0;", "pub const patch = 12;", 1),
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

    # Keep the OCR button label and the asynchronous progress notice consistent.
    replace(
        root,
        "src/platform/windows/labels.tsv",
        "Recognizing text…\t正在识别...\t正在辨識...\t読み取り中...\t인식 중...\tLecture du texte...\tText wird erkannt...\tLeyendo el texto...",
        "Recognizing\t识别\t识别\t読み取り中...\t인식 중...\tLecture du texte...\tText wird erkannt...\tLeyendo el texto...",
        1,
    )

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
      ("src/capture/session.zig", "    modules: struct { ocr: bool = false } = .{},", "    modules: struct { ocr: bool = false } = .{},\n    // 0=automatic classifier; 1=table; 2=formula; 3=diagram understanding.\n    vl_ocr_task: u8 = 0xff,", 1),
      ("src/capture/session.zig", "    pub fn has_ocr(self: *const OverlaySession) bool {\n        return @import(\"features\").ocr and self.modules.ocr and self.cfg.ocr_enabled and self.platform.ocr_recognize_async != null;\n    }", "    pub fn has_ocr(self: *const OverlaySession) bool {\n        return @import(\"features\").ocr and self.modules.ocr and self.cfg.ocr_enabled and self.platform.ocr_recognize_async != null;\n    }\n\n    pub fn ocr_task(self: *const OverlaySession) u8 {\n        if (self.vl_ocr_task <= 3) return self.vl_ocr_task;\n        return self.cfg.trimp_vl_task;\n    }", 1),
      ("src/capture/session.zig", "                    .show_ocr = self.has_ocr(),", "                    .show_ocr = self.has_ocr(),\n                    .trimp_vl = self.cfg.ocr_engine == 7,", 1),
      ("src/capture/session.zig", "            .tool = self.active_tool,\n            .groups = self.groups,\n            .pin_edit = self.pin_edit,\n            .show_ocr = self.has_ocr(),", "            .tool = self.active_tool,\n            .groups = self.groups,\n            .pin_edit = self.pin_edit,\n            .show_ocr = self.has_ocr(),\n            .trimp_vl = self.cfg.ocr_engine == 7,", 1),
      ("src/capture/session.zig", "            .action_ocr => self.run_selection(.ocr_show),\n            .action_ocr_copy => self.run_selection(.ocr_copy),", "            .action_ocr => {\n                self.vl_ocr_task = self.cfg.trimp_vl_task;\n                self.run_selection(.ocr_show);\n            },\n            .action_ocr_table => {\n                self.vl_ocr_task = 1;\n                self.run_selection(.ocr_show);\n            },\n            .action_ocr_copy => {\n                if (self.cfg.ocr_engine == 7) {\n                    self.vl_ocr_task = 2;\n                    self.run_selection(.ocr_show);\n                } else self.run_selection(.ocr_copy);\n            },", 1),
      ("src/capture/session.zig", "        self.emit(.end, 0);\n        self.phase = .idle;\n        self.intent = .edit;", "        self.emit(.end, 0);\n        self.phase = .idle;\n        self.vl_ocr_task = 0xff;\n        self.intent = .edit;", 1),
    ]
    for rel, old, new, n in toolbar_patches:
        replace(root, rel, old, new, n)

    # Trimp 0.3.0 uses one Ctrl+O recognition action. The other legacy text-copy
    # and manual table/formula actions are hidden and their shortcuts disabled.
    auto_patches = [
      ("src/core/action.zig",
       "        .ocr, .ocr_copy => features.ocr,",
       "        .ocr, .ocr_copy => false,", 1),
      ("src/core/action.zig",
       "        .ocr, .ocr_copy, .ocr_table => features.ocr,",
       "        .ocr => features.ocr,\n        .ocr_copy, .ocr_table => false,", 1),
      ("src/core/action.zig",
       '    "F4",\n    "Shift+F4",',
       '    "None",\n    "None",', 1),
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


    # Add first-class file export to the existing native OCR result panel.
    ocr_copy_old = r"""static void ocr_copy(ocr_view_t *v) {
    int n = GetWindowTextLengthW(v->edit);
    if (n <= 0) return;
    HGLOBAL mem = GlobalAlloc(GMEM_MOVEABLE, ((size_t)n + 1) * sizeof(wchar_t));
    wchar_t *text = mem ? GlobalLock(mem) : NULL;
    if (text && !GetWindowTextW(v->edit, text, n + 1)) {
        GlobalUnlock(mem);
        text = NULL;
    }
    if (publish_text(v->hwnd, mem, text, &v->anchor)) ocr_close(v, true);
    else MessageBeep(MB_ICONWARNING);
}"""
    ocr_save_impl = r'''
static char *ocr_csv_from_tsv(const char *src, size_t len, size_t *out_len) {
    if (!src || !out_len || len > (SIZE_MAX - 64) / 3) return NULL;
    char *out = malloc(len * 3 + 64);
    if (!out) return NULL;
    size_t i = 0, used = 0;
    while (i < len) {
        size_t start = i;
        while (i < len && src[i] != '\t' && src[i] != '\r' && src[i] != '\n') ++i;
        size_t cell_len = i - start;
        bool quote = cell_len && (src[start] == ' ' || src[start] == '\t' || src[start + cell_len - 1] == ' ');
        for (size_t j = start; j < i; ++j)
            if (src[j] == ',' || src[j] == '"' || src[j] == '\r' || src[j] == '\n') quote = true;
        if (quote) out[used++] = '"';
        for (size_t j = start; j < i; ++j) {
            if (src[j] == '"') out[used++] = '"';
            out[used++] = src[j];
        }
        if (quote) out[used++] = '"';
        if (i < len && src[i] == '\t') {
            out[used++] = ',';
            ++i;
        } else if (i < len) {
            if (src[i] == '\r') ++i;
            if (i < len && src[i] == '\n') ++i;
            out[used++] = '\r';
            out[used++] = '\n';
        }
    }
    *out_len = used;
    return out;
}

static bool ocr_write_export(const wchar_t *path, const char *data, size_t len, bool csv) {
    HANDLE file = CreateFileW(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) return false;
    bool ok = true;
    if (csv) {
        static const BYTE bom[] = {0xef, 0xbb, 0xbf};
        DWORD written = 0;
        ok = WriteFile(file, bom, sizeof(bom), &written, NULL) && written == sizeof(bom);
    }
    size_t offset = 0;
    while (ok && offset < len) {
        DWORD chunk = (DWORD)min(len - offset, (size_t)(1u << 20));
        DWORD written = 0;
        ok = WriteFile(file, data + offset, chunk, &written, NULL) && written == chunk;
        offset += written;
    }
    if (!CloseHandle(file)) ok = false;
    if (!ok) DeleteFileW(path);
    return ok;
}

static void ocr_save(ocr_view_t *v) {
    if (!v || !v->edit) return;
    bool csv = v->export_kind == 1 && !v->markdown;
    bool markdown = v->export_kind == 1 && v->markdown;
    bool diagram = v->export_kind == 2;
    bool svg = false, json = false, diagram_markdown = false;
    const wchar_t *filter = diagram ?
                            L"SVG (*.svg)\0*.svg\0JSON (*.json)\0*.json\0Markdown (*.md)\0*.md\0Text (*.txt)\0*.txt\0\0" :
                            csv ? L"CSV (*.csv)\0*.csv\0\0" :
                            markdown ? L"Markdown (*.md)\0*.md\0\0" : L"Text (*.txt)\0*.txt\0\0";
    const wchar_t *ext = csv ? L"csv" : markdown ? L"md" : diagram ? L"svg" : L"txt";
    wchar_t path[MAX_PATH];
    lstrcpyW(path, csv ? L"Trimp.csv" : markdown ? L"Trimp.md" : diagram ? L"Trimp.svg" : L"Trimp.txt");
    OPENFILENAMEW ofn = {0};
    ofn.lStructSize = sizeof(ofn);
    ofn.hwndOwner = v->hwnd;
    ofn.lpstrFilter = filter;
    ofn.lpstrDefExt = ext;
    ofn.lpstrFile = path;
    ofn.nMaxFile = ARRAYSIZE(path);
    ofn.Flags = OFN_OVERWRITEPROMPT | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR;
    if (!GetSaveFileNameW(&ofn)) {
        if (CommDlgExtendedError()) MessageBeep(MB_ICONWARNING);
        return;
    }
    if (diagram) {
        svg = ofn.nFilterIndex == 1;
        json = ofn.nFilterIndex == 2;
        diagram_markdown = ofn.nFilterIndex == 3;
        const wchar_t *selected_ext = svg ? L"svg" : json ? L"json" : diagram_markdown ? L"md" : L"txt";
        wchar_t *slash = wcsrchr(path, L'\\');
        wchar_t *dot = wcsrchr(path, L'.');
        if (!dot || (slash && dot < slash)) dot = path + lstrlenW(path);
        *dot = 0;
        lstrcatW(path, L".");
        lstrcatW(path, selected_ext);
    }

    const char *utf8 = NULL;
    size_t utf8_len = 0;
    char *owned_utf8 = NULL, *csv_text = NULL;
    if (svg) {
        if (!v->export_svg || !v->export_svg_len) {
            MessageBeep(MB_ICONWARNING);
            return;
        }
        utf8 = v->export_svg;
        utf8_len = v->export_svg_len;
    } else if (json && v->export_text && v->export_len) {
        utf8 = v->export_text;
        utf8_len = v->export_len;
    } else {
        int units = GetWindowTextLengthW(v->edit);
        if (units <= 0) return;
        wchar_t *wide = malloc(((size_t)units + 1) * sizeof(wchar_t));
        if (!wide || GetWindowTextW(v->edit, wide, units + 1) != units) {
            free(wide);
            return;
        }
        int bytes = WideCharToMultiByte(CP_UTF8, 0, wide, units, NULL, 0, NULL, NULL);
        if (bytes <= 0) {
            free(wide);
            return;
        }
        owned_utf8 = malloc((size_t)bytes);
        if (owned_utf8) WideCharToMultiByte(CP_UTF8, 0, wide, units, owned_utf8, bytes, NULL, NULL);
        free(wide);
        if (!owned_utf8) return;
        utf8 = owned_utf8;
        utf8_len = (size_t)bytes;
    }
    if (csv) {
        size_t converted_len = 0;
        csv_text = ocr_csv_from_tsv(utf8, utf8_len, &converted_len);
        if (!csv_text) {
            free(owned_utf8);
            MessageBeep(MB_ICONWARNING);
            return;
        }
        utf8 = csv_text;
        utf8_len = converted_len;
    }
    if (ocr_write_export(path, utf8, utf8_len, csv)) win_command_notice(path);
    else MessageBeep(MB_ICONWARNING);
    free(csv_text);
    free(owned_utf8);
}
'''
    replace(root, "src/platform/windows/win_io.c", "enum { OCR_EDIT = 1000, OCR_COPY, OCR_TABLE, OCR_MD };",
            "enum { OCR_EDIT = 1000, OCR_COPY, OCR_TABLE, OCR_MD, OCR_SAVE };", 1)
    replace(root, "src/platform/windows/win_io.c",
            "    bool dark, table, markdown;\n    POINT anchor;\n    wchar_t *draft[3];\n    size_t len;\n    char text[];",
            "    bool dark, table, markdown;\n    unsigned export_kind; /* 0=text, 1=table, 2=diagram */\n    char *export_text;\n    size_t export_len;\n    char *export_svg;\n    size_t export_svg_len;\n    POINT anchor;\n    wchar_t *draft[3];\n    size_t len;\n    char text[];", 1)
    replace(root, "src/platform/windows/win_io.c", ocr_copy_old, ocr_copy_old + "\n" + ocr_save_impl, 1)
    replace(root, "src/platform/windows/win_io.c",
            "    int w = max(1, min(ocr_px(v, 84), (r.right - 5 * gap) / 4));\n    const int width[] = { w, min(ocr_px(v, 72), w), min(ocr_px(v, 104), w + gap) };\n    const int ids[] = { OCR_COPY, OCR_TABLE, OCR_MD };",
            "    int w = max(1, min(ocr_px(v, 76), (r.right - 5 * gap) / 4));\n    const int width[] = { w, min(ocr_px(v, 72), w), min(ocr_px(v, 104), w + gap), w };\n    const int ids[] = { OCR_COPY, OCR_TABLE, OCR_MD, OCR_SAVE };", 1)
    replace(root, "src/platform/windows/win_io.c",
            "            bool copy = d->CtlID == OCR_COPY && !(d->itemState & ODS_DISABLED);",
            "            bool copy = (d->CtlID == OCR_COPY || d->CtlID == OCR_SAVE) && !(d->itemState & ODS_DISABLED);", 1)

    ocr_open_prefix_old = """static void ocr_open(win_context_t *win, win_display_slot_t *slot, snip_rect_t region, const char *text, size_t len) {
    if (!win || !text || len > 16 * 1024 * 1024) return;"""
    ocr_open_prefix_new = r"""static void ocr_open(win_context_t *win, win_display_slot_t *slot, snip_rect_t region, const char *text, size_t len) {
    const char *payload = text, *export_text = NULL, *export_svg = NULL;
    size_t payload_len = len, export_len = 0, export_svg_len = 0;
    unsigned export_kind = 0;
    static const char table_marker[] = "@@TRIMP_TABLE_TSV@@";
    static const char text_marker[] = "@@TRIMP_TEXT@@";
    static const char diagram_md_marker[] = "@@TRIMP_DIAGRAM_MD@@";
    static const char diagram_json_marker[] = "@@TRIMP_DIAGRAM_JSON@@";
    static const char diagram_svg_marker[] = "@@TRIMP_DIAGRAM_SVG@@";
    if (text && len >= sizeof(table_marker) - 1 && !memcmp(text, table_marker, sizeof(table_marker) - 1)) {
        export_kind = 1;
        payload = text + sizeof(table_marker) - 1;
        payload_len = len - (sizeof(table_marker) - 1);
        if (payload_len && *payload == '\r') { ++payload; --payload_len; }
        if (payload_len && *payload == '\n') { ++payload; --payload_len; }
    } else if (text && len >= sizeof(text_marker) - 1 && !memcmp(text, text_marker, sizeof(text_marker) - 1)) {
        payload = text + sizeof(text_marker) - 1;
        payload_len = len - (sizeof(text_marker) - 1);
        if (payload_len && *payload == '\r') { ++payload; --payload_len; }
        if (payload_len && *payload == '\n') { ++payload; --payload_len; }
    } else if (text && len >= sizeof(diagram_md_marker) - 1 &&
               !memcmp(text, diagram_md_marker, sizeof(diagram_md_marker) - 1)) {
        export_kind = 2;
        payload = text + sizeof(diagram_md_marker) - 1;
        payload_len = len - (sizeof(diagram_md_marker) - 1);
        if (payload_len && *payload == '\r') { ++payload; --payload_len; }
        if (payload_len && *payload == '\n') { ++payload; --payload_len; }
        char *tag = strstr(payload, "\n@@TRIMP_DIAGRAM_JSON@@");
        if (tag) {
            payload_len = (size_t)(tag - payload);
            export_text = tag + 1 + sizeof(diagram_json_marker) - 1;
            if (*export_text == '\r') ++export_text;
            if (*export_text == '\n') ++export_text;
            char *svg_tag = strstr(export_text, "\n@@TRIMP_DIAGRAM_SVG@@");
            if (svg_tag) {
                export_len = (size_t)(svg_tag - export_text);
                export_svg = svg_tag + 1 + sizeof(diagram_svg_marker) - 1;
                if (*export_svg == '\r') ++export_svg;
                if (*export_svg == '\n') ++export_svg;
                export_svg_len = len - (size_t)(export_svg - text);
            } else {
                export_len = len - (size_t)(export_text - text);
            }
        } else {
            export_kind = 0;
        }
    } else if (text && len >= sizeof(diagram_json_marker) - 1 &&
               !memcmp(text, diagram_json_marker, sizeof(diagram_json_marker) - 1)) {
        export_kind = 2;
        payload = text + sizeof(diagram_json_marker) - 1;
        payload_len = len - (sizeof(diagram_json_marker) - 1);
        if (payload_len && *payload == '\r') { ++payload; --payload_len; }
        if (payload_len && *payload == '\n') { ++payload; --payload_len; }
        export_text = payload;
        export_len = payload_len;
    } else if (text && memchr(text, '\t', len)) {
        export_kind = 1;
    }
    if (export_kind == 0 && payload && memchr(payload, '\t', payload_len)) export_kind = 1;
    if (!win || !payload || payload_len > 16 * 1024 * 1024) return;"""
    replace(root, "src/platform/windows/win_io.c", ocr_open_prefix_old, ocr_open_prefix_new, 1)
    replace(root, "src/platform/windows/win_io.c",
            "    v->len = len;\n    memcpy(v->text, text, len);",
            "    v->len = payload_len;\n    v->export_kind = export_kind;\n    memcpy(v->text, payload, payload_len);\n    if (export_text && export_len) {\n        v->export_text = malloc(export_len + 1);\n        if (!v->export_text) { free(v); DestroyWindow(hwnd); return; }\n        memcpy(v->export_text, export_text, export_len);\n        v->export_text[export_len] = 0;\n        v->export_len = export_len;\n    }\n    if (export_svg && export_svg_len) {\n        v->export_svg = malloc(export_svg_len + 1);\n        if (!v->export_svg) { free(v->export_text); free(v); DestroyWindow(hwnd); return; }\n        memcpy(v->export_svg, export_svg, export_svg_len);\n        v->export_svg[export_svg_len] = 0;\n        v->export_svg_len = export_svg_len;\n    }", 1)
    replace(root, "src/platform/windows/win_io.c",
            "        bool table = memchr(text, '\\t', len) != NULL;",
            "        bool table = export_kind == 1 || memchr(payload, '\\t', payload_len) != NULL;", 1)
    replace(root, "src/platform/windows/win_io.c",
            "        }\n        int columns = ocr_edit(v, table, false);",
            "        }\n        if (!CreateWindowExW(0, L\"BUTTON\", L\"Save\", WS_CHILD | WS_VISIBLE | BS_OWNERDRAW,\n                             0, 0, 1, 1, hwnd, (HMENU)(INT_PTR)OCR_SAVE, win->instance, NULL)) {\n            DestroyWindow(hwnd);\n            return;\n        }\n        int columns = ocr_edit(v, table, false);", 1)
    replace(root, "src/platform/windows/win_io.c",
            "                case OCR_MD: ocr_edit(v, true, !v->markdown); return 0;",
            "                case OCR_MD: ocr_edit(v, true, !v->markdown); return 0;\n                case OCR_SAVE: ocr_save(v); return 0;", 1)
    replace(root, "src/platform/windows/win_io.c",
            "            for (size_t i = 0; i < ARRAYSIZE(v->draft); ++i) free(v->draft[i]);\n            free(v);",
            "            for (size_t i = 0; i < ARRAYSIZE(v->draft); ++i) free(v->draft[i]);\n            free(v->export_text);\n            free(v->export_svg);\n            free(v);", 1)

    (root / ".trimp-patched").write_text(BASE_COMMIT + "\nTrimp portable_standard 0.3.12\n", encoding="ascii")
    print("Trimp portable_standard source patch applied.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
