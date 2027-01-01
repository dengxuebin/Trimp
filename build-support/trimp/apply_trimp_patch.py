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
      ("src/version.zig", "pub const patch = 0;", "pub const patch = 4;", 1),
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
    bool json = v->export_kind == 2;
    const wchar_t *filter = csv ? L"CSV (*.csv)\0*.csv\0\0" :
                            markdown ? L"Markdown (*.md)\0*.md\0\0" :
                            json ? L"JSON (*.json)\0*.json\0\0" : L"Text (*.txt)\0*.txt\0\0";
    const wchar_t *ext = csv ? L"csv" : markdown ? L"md" : json ? L"json" : L"txt";
    wchar_t path[MAX_PATH];
    lstrcpyW(path, csv ? L"Trimp.csv" : markdown ? L"Trimp.md" : json ? L"Trimp.json" : L"Trimp.txt");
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

    const char *utf8 = NULL;
    size_t utf8_len = 0;
    char *owned_utf8 = NULL, *csv_text = NULL;
    if (json && v->export_text && v->export_len) {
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
            "enum { OCR_EDIT = 1000, OCR_COPY, OCR_TABLE, OCR_MD, OCR_SAVE, OCR_JSON };", 1)
    replace(root, "src/platform/windows/win_io.c",
            "    bool dark, table, markdown;\n    POINT anchor;\n    wchar_t *draft[3];\n    size_t len;\n    char text[];",
            "    bool dark, table, markdown, diagram;\n    unsigned export_kind; /* 0=text, 1=table, 2=diagram */\n    char *export_text;\n    size_t export_len;\n    struct { wchar_t id[80], label[256], shape[24]; double x, y; } nodes[128];\n    struct { wchar_t from[80], to[80], label[160], direction[16]; } edges[256];\n    unsigned node_count, edge_count;\n    wchar_t diagram_title[256], diagram_summary[1024];\n    POINT anchor;\n    wchar_t *draft[3];\n    size_t len;\n    char text[];", 1)

    diagram_view_impl = r'''
static bool ocr_write_export(const wchar_t *path, const char *data, size_t len, bool csv);
static void ocr_save(ocr_view_t *v);
static const char *td_ws(const char *p) {
    while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') ++p;
    return p;
}
static const char *td_string_end(const char *p) {
    if (!p || *p != '"') return NULL;
    ++p;
    while (*p) {
        if (*p == '\\') { if (!p[1]) return NULL; p += 2; continue; }
        if (*p++ == '"') return p;
    }
    return NULL;
}
static const char *td_skip(const char *p) {
    p = td_ws(p);
    if (*p == '"') return td_string_end(p);
    if (*p == '{') {
        ++p;
        for (;;) {
            p = td_ws(p);
            if (*p == '}') return p + 1;
            const char *k = td_string_end(p);
            if (!k) return NULL;
            p = td_ws(k);
            if (*p++ != ':') return NULL;
            p = td_skip(p);
            if (!p) return NULL;
            p = td_ws(p);
            if (*p == ',') { ++p; continue; }
            if (*p == '}') return p + 1;
            return NULL;
        }
    }
    if (*p == '[') {
        ++p;
        for (;;) {
            p = td_ws(p);
            if (*p == ']') return p + 1;
            p = td_skip(p);
            if (!p) return NULL;
            p = td_ws(p);
            if (*p == ',') { ++p; continue; }
            if (*p == ']') return p + 1;
            return NULL;
        }
    }
    const char *start = p;
    while (*p && *p != ',' && *p != ']' && *p != '}' && *p != '\r' && *p != '\n') ++p;
    return p > start ? p : NULL;
}
static const char *td_prop(const char *object, const char *name) {
    if (!object || *td_ws(object) != '{') return NULL;
    const char *p = td_ws(object) + 1;
    size_t wanted = strlen(name);
    for (;;) {
        p = td_ws(p);
        if (*p == '}' || !*p) return NULL;
        const char *key_end = td_string_end(p);
        if (!key_end) return NULL;
        bool match = (size_t)(key_end - p) == wanted + 2 && !memcmp(p + 1, name, wanted);
        p = td_ws(key_end);
        if (*p++ != ':') return NULL;
        const char *value = td_ws(p);
        if (match) return value;
        p = td_skip(value);
        if (!p) return NULL;
        p = td_ws(p);
        if (*p == ',') { ++p; continue; }
        return NULL;
    }
}
static bool td_utf8(unsigned cp, char *out, size_t cap, size_t *used) {
    unsigned char b[4]; size_t n;
    if (cp <= 0x7f) { b[0] = (unsigned char)cp; n = 1; }
    else if (cp <= 0x7ff) { b[0] = 0xc0 | (cp >> 6); b[1] = 0x80 | (cp & 63); n = 2; }
    else if (cp <= 0xffff) { b[0] = 0xe0 | (cp >> 12); b[1] = 0x80 | ((cp >> 6) & 63); b[2] = 0x80 | (cp & 63); n = 3; }
    else if (cp <= 0x10ffff) { b[0] = 0xf0 | (cp >> 18); b[1] = 0x80 | ((cp >> 12) & 63); b[2] = 0x80 | ((cp >> 6) & 63); b[3] = 0x80 | (cp & 63); n = 4; }
    else return false;
    if (*used + n >= cap) return false;
    memcpy(out + *used, b, n); *used += n;
    return true;
}
static unsigned td_hex4(const char *p, bool *ok) {
    unsigned value = 0; *ok = true;
    for (unsigned i = 0; i < 4; ++i) {
        char c = p[i]; unsigned d;
        if (c >= '0' && c <= '9') d = (unsigned)(c - '0');
        else if (c >= 'a' && c <= 'f') d = (unsigned)(c - 'a' + 10);
        else if (c >= 'A' && c <= 'F') d = (unsigned)(c - 'A' + 10);
        else { *ok = false; return 0; }
        value = (value << 4) | d;
    }
    return value;
}
static bool td_decode(const char *p, wchar_t *out, size_t cap) {
    if (!p || *p != '"' || !out || cap < 1) return false;
    char utf8[8192]; size_t used = 0; ++p;
    while (*p && *p != '"') {
        unsigned cp = (unsigned char)*p++;
        if (cp != '\\') {
            if (used + 1 >= sizeof(utf8)) break;
            utf8[used++] = (char)cp;
            continue;
        }
        char esc = *p++;
        if (!esc) return false;
        if (esc == '"' || esc == '\\' || esc == '/') cp = (unsigned char)esc;
        else if (esc == 'b') cp = '\b';
        else if (esc == 'f') cp = '\f';
        else if (esc == 'n') cp = '\n';
        else if (esc == 'r') cp = '\r';
        else if (esc == 't') cp = '\t';
        else if (esc == 'u') {
            bool ok = false; cp = td_hex4(p, &ok); if (!ok) return false; p += 4;
            if (cp >= 0xd800 && cp <= 0xdbff && p[0] == '\\' && p[1] == 'u') {
                bool ok2 = false; unsigned low = td_hex4(p + 2, &ok2);
                if (ok2 && low >= 0xdc00 && low <= 0xdfff) {
                    cp = 0x10000 + ((cp - 0xd800) << 10) + (low - 0xdc00); p += 6;
                }
            }
        } else return false;
        if (cp < 0x20 && cp != '\n' && cp != '\r' && cp != '\t') return false;
        if (!td_utf8(cp, utf8, sizeof(utf8), &used)) break;
    }
    if (*p != '"') return false;
    int n = MultiByteToWideChar(CP_UTF8, 0, utf8, (int)used, out, (int)cap - 1);
    if (n < 0) return false;
    out[n] = 0;
    return true;
}
static double td_number(const char *p, double fallback) {
    if (!p) return fallback;
    p = td_ws(p);
    char *end = NULL;
    double value = strtod(p, &end);
    return end == p ? fallback : value;
}
static int td_find_node(const ocr_view_t *v, const wchar_t *id) {
    for (unsigned i = 0; i < v->node_count; ++i)
        if (wcscmp(v->nodes[i].id, id) == 0) return (int)i;
    return -1;
}
static bool td_parse_diagram(ocr_view_t *v) {
    if (!v || !v->len) return false;
    v->diagram_title[0] = 0; v->diagram_summary[0] = 0;
    const char *title = td_prop(v->text, "title");
    const char *summary = td_prop(v->text, "summary");
    if (title) td_decode(title, v->diagram_title, ARRAYSIZE(v->diagram_title));
    if (summary) td_decode(summary, v->diagram_summary, ARRAYSIZE(v->diagram_summary));
    const char *nodes = td_prop(v->text, "nodes");
    if (!nodes || *td_ws(nodes) != '[') return false;
    const char *p = td_ws(nodes) + 1;
    while (v->node_count < ARRAYSIZE(v->nodes)) {
        p = td_ws(p);
        if (*p == ']') break;
        if (!*p) return false;
        const char *next = td_skip(p);
        if (!next) return false;
        if (*p == '{') {
            unsigned i = v->node_count;
            if (!td_decode(td_prop(p, "id"), v->nodes[i].id, ARRAYSIZE(v->nodes[i].id)))
                _snwprintf(v->nodes[i].id, ARRAYSIZE(v->nodes[i].id) - 1, L"node-%u", i + 1);
            if (!td_decode(td_prop(p, "label"), v->nodes[i].label, ARRAYSIZE(v->nodes[i].label)))
                lstrcpynW(v->nodes[i].label, L"(unlabeled)", ARRAYSIZE(v->nodes[i].label));
            if (!td_decode(td_prop(p, "shape"), v->nodes[i].shape, ARRAYSIZE(v->nodes[i].shape)))
                lstrcpynW(v->nodes[i].shape, L"round_rect", ARRAYSIZE(v->nodes[i].shape));
            v->nodes[i].x = td_number(td_prop(p, "x"), -1);
            v->nodes[i].y = td_number(td_prop(p, "y"), -1);
            if (v->nodes[i].x < 0 || v->nodes[i].x > 1 || v->nodes[i].y < 0 || v->nodes[i].y > 1) {
                v->nodes[i].x = ((i % 5) + 0.5) / 5.0;
                v->nodes[i].y = ((i / 5) % 5 + 0.5) / 5.0;
            }
            ++v->node_count;
        }
        p = td_ws(next);
        if (*p == ',') { ++p; continue; }
        if (*p == ']') break;
        return false;
    }
    if (!v->node_count) return false;
    bool same = true;
    for (unsigned i = 1; i < v->node_count; ++i)
        if (fabs(v->nodes[i].x - v->nodes[0].x) > 0.001 || fabs(v->nodes[i].y - v->nodes[0].y) > 0.001) same = false;
    if (same && v->node_count > 1) for (unsigned i = 0; i < v->node_count; ++i) {
        v->nodes[i].x = ((i % 5) + 0.5) / 5.0;
        v->nodes[i].y = ((i / 5) % 5 + 0.5) / 5.0;
    }
    const char *edges = td_prop(v->text, "edges");
    if (edges && *td_ws(edges) == '[') {
        p = td_ws(edges) + 1;
        while (v->edge_count < ARRAYSIZE(v->edges)) {
            p = td_ws(p);
            if (*p == ']') break;
            if (!*p) return false;
            const char *next = td_skip(p);
            if (!next) return false;
            if (*p == '{') {
                unsigned i = v->edge_count;
                bool a = td_decode(td_prop(p, "from"), v->edges[i].from, ARRAYSIZE(v->edges[i].from));
                bool b = td_decode(td_prop(p, "to"), v->edges[i].to, ARRAYSIZE(v->edges[i].to));
                if (a && b && td_find_node(v, v->edges[i].from) >= 0 && td_find_node(v, v->edges[i].to) >= 0) {
                    td_decode(td_prop(p, "label"), v->edges[i].label, ARRAYSIZE(v->edges[i].label));
                    td_decode(td_prop(p, "direction"), v->edges[i].direction, ARRAYSIZE(v->edges[i].direction));
                    ++v->edge_count;
                }
            }
            p = td_ws(next);
            if (*p == ',') { ++p; continue; }
            if (*p == ']') break;
            return false;
        }
    }
    return true;
}
static RECT td_node_rect(const ocr_view_t *v, unsigned i, RECT area) {
    const int width = 180, height = 68;
    int aw = max(1, area.right - area.left - width - 32);
    int ah = max(1, area.bottom - area.top - height - 32);
    int cx = area.left + 16 + (int)(v->nodes[i].x * aw) + width / 2;
    int cy = area.top + 16 + (int)(v->nodes[i].y * ah) + height / 2;
    return (RECT){cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2};
}
static void td_arrow(HDC dc, POINT a, POINT b, COLORREF color) {
    int dx = b.x - a.x, dy = b.y - a.y;
    double len = sqrt((double)dx * dx + (double)dy * dy);
    if (len < 1) return;
    double ux = dx / len, uy = dy / len;
    POINT tri[3] = { b,
        {(LONG)(b.x - ux * 13 - uy * 6), (LONG)(b.y - uy * 13 + ux * 6)},
        {(LONG)(b.x - ux * 13 + uy * 6), (LONG)(b.y - uy * 13 - ux * 6)} };
    HBRUSH brush = CreateSolidBrush(color); HPEN pen = CreatePen(PS_SOLID, 1, color);
    HGDIOBJ oldp = SelectObject(dc, pen), oldb = SelectObject(dc, brush);
    Polygon(dc, tri, 3);
    SelectObject(dc, oldp); SelectObject(dc, oldb); DeleteObject(pen); DeleteObject(brush);
}
static void td_edge_draw(HDC dc, const ocr_view_t *v, const RECT *rects, unsigned i, COLORREF color) {
    int a = td_find_node(v, v->edges[i].from), b = td_find_node(v, v->edges[i].to);
    if (a < 0 || b < 0 || a == b) return;
    RECT ra = rects[a], rb = rects[b];
    POINT ca = {(ra.left + ra.right) / 2, (ra.top + ra.bottom) / 2};
    POINT cb = {(rb.left + rb.right) / 2, (rb.top + rb.bottom) / 2};
    bool backwards = wcscmp(v->edges[i].direction, L"backward") == 0;
    bool both = wcscmp(v->edges[i].direction, L"both") == 0;
    if (backwards) { POINT t = ca; ca = cb; cb = t; RECT tr = ra; ra = rb; rb = tr; }
    int dx = cb.x - ca.x, dy = cb.y - ca.y;
    double norm = sqrt((double)dx * dx + (double)dy * dy);
    if (norm < 1) return;
    double fa = min((double)(ra.right-ra.left)/2.0/max(1.0,fabs((double)dx)),
                    (double)(ra.bottom-ra.top)/2.0/max(1.0,fabs((double)dy)));
    double fb = min((double)(rb.right-rb.left)/2.0/max(1.0,fabs((double)dx)),
                    (double)(rb.bottom-rb.top)/2.0/max(1.0,fabs((double)dy)));
    POINT start = {(LONG)(ca.x + dx*fa),(LONG)(ca.y + dy*fa)};
    POINT end = {(LONG)(cb.x - dx*fb),(LONG)(cb.y - dy*fb)};
    HPEN pen=CreatePen(PS_SOLID,2,color), old=(HPEN)SelectObject(dc,pen);
    MoveToEx(dc,start.x,start.y,NULL); LineTo(dc,end.x,end.y);
    SelectObject(dc,old); DeleteObject(pen);
    if (wcscmp(v->edges[i].direction,L"none") != 0) td_arrow(dc,start,end,color);
    if (both) td_arrow(dc,end,start,color);
    if (v->edges[i].label[0]) {
        int mx=(start.x+end.x)/2,my=(start.y+end.y)/2;
        RECT label={mx-70,my-14,mx+70,my+14};
        SetBkMode(dc,OPAQUE); SetBkColor(dc,v->dark?RGB(34,34,34):RGB(255,255,255));
        SetTextColor(dc,color);
        DrawTextW(dc,v->edges[i].label,-1,&label,DT_CENTER|DT_VCENTER|DT_SINGLELINE|DT_END_ELLIPSIS);
        SetBkMode(dc,TRANSPARENT);
    }
}
static void td_diagram_draw(ocr_view_t *v, HDC dc, RECT client) {
    const int gap=ocr_px(v,14), toolbar=ocr_px(v,44);
    RECT footer={client.left,client.bottom-toolbar,client.right,client.bottom};
    SetDCBrushColor(dc,v->dark?RGB(44,44,44):RGB(243,243,243));
    FillRect(dc,&footer,GetStockObject(DC_BRUSH));
    SetBkMode(dc,TRANSPARENT); SetTextColor(dc,v->dark?RGB(241,241,241):RGB(33,33,33));
    SelectObject(dc,v->font);
    RECT title={client.left+gap,client.top+gap,client.right-gap,client.top+ocr_px(v,36)};
    if (v->diagram_title[0]) DrawTextW(dc,v->diagram_title,-1,&title,DT_LEFT|DT_VCENTER|DT_SINGLELINE|DT_END_ELLIPSIS);
    RECT summary={client.left+gap,client.top+ocr_px(v,42),client.right-gap,client.top+ocr_px(v,104)};
    if (v->diagram_summary[0]) DrawTextW(dc,v->diagram_summary,-1,&summary,DT_LEFT|DT_TOP|DT_WORDBREAK|DT_END_ELLIPSIS);
    RECT area={client.left+gap,client.top+ocr_px(v,112),client.right-gap,client.bottom-toolbar-gap};
    RECT rects[128]; for(unsigned i=0;i<v->node_count;++i) rects[i]=td_node_rect(v,i,area);
    COLORREF edge=v->dark?RGB(178,195,211):RGB(80,94,109);
    for(unsigned i=0;i<v->edge_count;++i) td_edge_draw(dc,v,rects,i,edge);
    COLORREF outline=v->dark?RGB(101,160,210):RGB(46,105,156);
    COLORREF fill=v->dark?RGB(49,65,80):RGB(231,242,252);
    HPEN pen=CreatePen(PS_SOLID,2,outline); HBRUSH brush=CreateSolidBrush(fill);
    HGDIOBJ oldp=SelectObject(dc,pen),oldb=SelectObject(dc,brush);
    for(unsigned i=0;i<v->node_count;++i){
        RECT r=rects[i]; const wchar_t *shape=v->nodes[i].shape;
        if(wcscmp(shape,L"ellipse")==0) Ellipse(dc,r.left,r.top,r.right,r.bottom);
        else if(wcscmp(shape,L"diamond")==0){
            POINT pts[4]={{(r.left+r.right)/2,r.top},{r.right,(r.top+r.bottom)/2},
                           {(r.left+r.right)/2,r.bottom},{r.left,(r.top+r.bottom)/2}};
            Polygon(dc,pts,4);
        } else RoundRect(dc,r.left,r.top,r.right,r.bottom,ocr_px(v,12),ocr_px(v,12));
        RECT label={r.left+8,r.top+5,r.right-8,r.bottom-5};
        SetTextColor(dc,v->dark?RGB(247,247,247):RGB(25,35,45));
        DrawTextW(dc,v->nodes[i].label,-1,&label,DT_CENTER|DT_VCENTER|DT_WORDBREAK|DT_END_ELLIPSIS|DT_NOPREFIX);
    }
    SelectObject(dc,oldp); SelectObject(dc,oldb); DeleteObject(pen); DeleteObject(brush);
}
typedef struct { char *data; size_t length, capacity; bool failed; } td_svg_t;
static void td_svg_add(td_svg_t *s,const char *text){
    if(!s||!text||s->failed)return; size_t n=strlen(text);
    if(s->length>=s->capacity || n>s->capacity-s->length-1){s->failed=true;return;}
    memcpy(s->data+s->length,text,n);s->length+=n;s->data[s->length]=0;
}
static void td_svg_format(td_svg_t *s,const char *fmt,...){
    if(!s||s->failed)return;va_list args;va_start(args,fmt);
    int n=vsnprintf(s->data+s->length,s->capacity-s->length,fmt,args);va_end(args);
    if(n<0||(size_t)n>=s->capacity-s->length){s->failed=true;return;}s->length+=(size_t)n;
}
static void td_svg_text(td_svg_t *s,const wchar_t *wide){
    if(!wide||!*wide||s->failed)return;
    int n=WideCharToMultiByte(CP_UTF8,0,wide,-1,NULL,0,NULL,NULL);
    if(n<=0||n>8192){s->failed=true;return;}
    char *utf8=malloc((size_t)n);if(!utf8){s->failed=true;return;}
    WideCharToMultiByte(CP_UTF8,0,wide,-1,utf8,n,NULL,NULL);
    for(const unsigned char *p=(const unsigned char*)utf8;*p&&!s->failed;++p){
        char ch[2]={(char)*p,0};
        switch(*p){case '&':td_svg_add(s,"&amp;");break;case '<':td_svg_add(s,"&lt;");break;
        case '>':td_svg_add(s,"&gt;");break;case '"':td_svg_add(s,"&quot;");break;
        case '\'':td_svg_add(s,"&apos;");break;case '\r':break;default:td_svg_add(s,ch);break;}
    }
    free(utf8);
}
static char *td_build_svg(const ocr_view_t *v,size_t *length){
    td_svg_t s={0};s.capacity=4u*1024u*1024u;s.data=malloc(s.capacity);
    if(!s.data)return NULL;s.data[0]=0;
    td_svg_add(&s,"<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"1200\" height=\"800\" viewBox=\"0 0 1200 800\">\n");
    td_svg_add(&s,"<defs><marker id=\"arrow\" markerWidth=\"10\" markerHeight=\"8\" refX=\"9\" refY=\"4\" orient=\"auto\"><path d=\"M0,0 L10,4 L0,8 Z\" fill=\"#526273\"/></marker></defs><rect width=\"1200\" height=\"800\" fill=\"#ffffff\"/>\n");
    td_svg_add(&s,"<text x=\"40\" y=\"48\" font-family=\"Segoe UI,Arial,sans-serif\" font-size=\"28\" font-weight=\"600\">");td_svg_text(&s,v->diagram_title);td_svg_add(&s,"</text>\n");
    td_svg_add(&s,"<text x=\"40\" y=\"82\" font-family=\"Segoe UI,Arial,sans-serif\" font-size=\"16\" fill=\"#405060\">");td_svg_text(&s,v->diagram_summary);td_svg_add(&s,"</text>\n");
    RECT area={40,150,1160,760},rects[128];for(unsigned i=0;i<v->node_count;++i)rects[i]=td_node_rect(v,i,area);
    for(unsigned i=0;i<v->edge_count;++i){
        int a=td_find_node(v,v->edges[i].from),b=td_find_node(v,v->edges[i].to);if(a<0||b<0||a==b)continue;
        RECT ra=rects[a],rb=rects[b];
        bool back=wcscmp(v->edges[i].direction,L"backward")==0,both=wcscmp(v->edges[i].direction,L"both")==0;
        if(back){RECT tr=ra;ra=rb;rb=tr;}
        int x1=(ra.left+ra.right)/2,y1=(ra.top+ra.bottom)/2,x2=(rb.left+rb.right)/2,y2=(rb.top+rb.bottom)/2;
        int dx=x2-x1,dy=y2-y1;double norm=sqrt((double)dx*dx+(double)dy*dy);if(norm<1)continue;
        double fa=min(90.0/max(1.0,fabs((double)dx)),34.0/max(1.0,fabs((double)dy)));
        double fb=fa;
        int sx=(int)(x1+dx*fa),sy=(int)(y1+dy*fa),ex=(int)(x2-dx*fb),ey=(int)(y2-dy*fb);
        const wchar_t *dir=v->edges[i].direction;
        td_svg_format(&s,"<path d=\"M %d %d L %d %d\" fill=\"none\" stroke=\"#526273\" stroke-width=\"2\"%s%s/>\n",
            sx,sy,ex,ey,wcscmp(dir,L"none")==0?"":" marker-end=\"url(#arrow)\"",both?" marker-start=\"url(#arrow)\"":"");
        if(v->edges[i].label[0]){td_svg_format(&s,"<text x=\"%d\" y=\"%d\" font-family=\"Segoe UI,Arial,sans-serif\" font-size=\"13\" text-anchor=\"middle\" fill=\"#334455\">",(x1+x2)/2,(y1+y2)/2-6);td_svg_text(&s,v->edges[i].label);td_svg_add(&s,"</text>\n");}
    }
    for(unsigned i=0;i<v->node_count;++i){
        RECT r=rects[i];const wchar_t *shape=v->nodes[i].shape;
        if(wcscmp(shape,L"ellipse")==0)td_svg_format(&s,"<ellipse cx=\"%d\" cy=\"%d\" rx=\"90\" ry=\"34\" fill=\"#e7f2fc\" stroke=\"#2e699c\" stroke-width=\"2\"/>\n",(r.left+r.right)/2,(r.top+r.bottom)/2);
        else if(wcscmp(shape,L"diamond")==0)td_svg_format(&s,"<polygon points=\"%d,%d %d,%d %d,%d %d,%d\" fill=\"#e7f2fc\" stroke=\"#2e699c\" stroke-width=\"2\"/>\n",(r.left+r.right)/2,r.top,r.right,(r.top+r.bottom)/2,(r.left+r.right)/2,r.bottom,r.left,(r.top+r.bottom)/2);
        else td_svg_format(&s,"<rect x=\"%d\" y=\"%d\" width=\"180\" height=\"68\" rx=\"12\" fill=\"#e7f2fc\" stroke=\"#2e699c\" stroke-width=\"2\"/>\n",r.left,r.top);
        td_svg_format(&s,"<text x=\"%d\" y=\"%d\" font-family=\"Segoe UI,Arial,sans-serif\" font-size=\"15\" text-anchor=\"middle\" dominant-baseline=\"middle\" fill=\"#19232d\">",(r.left+r.right)/2,(r.top+r.bottom)/2);
        td_svg_text(&s,v->nodes[i].label);td_svg_add(&s,"</text>\n");
    }
    td_svg_add(&s,"</svg>\n");
    if(s.failed){free(s.data);return NULL;}*length=s.length;return s.data;
}
static void td_save_svg(ocr_view_t *v){
    if(!v||!v->diagram||!v->node_count)return;size_t len=0;char *svg=td_build_svg(v,&len);
    if(!svg){MessageBeep(MB_ICONWARNING);return;}
    wchar_t path[MAX_PATH]=L"Trimp_diagram.svg";OPENFILENAMEW ofn={0};
    ofn.lStructSize=sizeof(ofn);ofn.hwndOwner=v->hwnd;ofn.lpstrFilter=L"SVG vector image (*.svg)\0*.svg\0\0";
    ofn.lpstrDefExt=L"svg";ofn.lpstrFile=path;ofn.nMaxFile=ARRAYSIZE(path);
    ofn.Flags=OFN_OVERWRITEPROMPT|OFN_PATHMUSTEXIST|OFN_NOCHANGEDIR;
    if(GetSaveFileNameW(&ofn)){if(ocr_write_export(path,svg,len,false))win_command_notice(path);else MessageBeep(MB_ICONWARNING);}
    else if(CommDlgExtendedError())MessageBeep(MB_ICONWARNING);free(svg);
}
static void td_save_json(ocr_view_t *v){
    if(!v)return;const char *json=v->export_text?v->export_text:v->text;
    size_t len=v->export_text?v->export_len:v->len;if(!json||!len)return;
    wchar_t path[MAX_PATH]=L"Trimp_diagram.json";OPENFILENAMEW ofn={0};
    ofn.lStructSize=sizeof(ofn);ofn.hwndOwner=v->hwnd;ofn.lpstrFilter=L"JSON graph (*.json)\0*.json\0\0";
    ofn.lpstrDefExt=L"json";ofn.lpstrFile=path;ofn.nMaxFile=ARRAYSIZE(path);
    ofn.Flags=OFN_OVERWRITEPROMPT|OFN_PATHMUSTEXIST|OFN_NOCHANGEDIR;
    if(GetSaveFileNameW(&ofn)){if(ocr_write_export(path,json,len,false))win_command_notice(path);else MessageBeep(MB_ICONWARNING);}
    else if(CommDlgExtendedError())MessageBeep(MB_ICONWARNING);
}
'''
    replace(root, "src/platform/windows/win_io.c", ocr_copy_old, ocr_copy_old + "\n" + ocr_save_impl, 1)
    replace(root, "src/platform/windows/win_io.c", "static int ocr_tabs(ocr_view_t *v, const wchar_t *text) {",
            diagram_view_impl + "\nstatic int ocr_tabs(ocr_view_t *v, const wchar_t *text) {", 1)
    replace(root, "src/platform/windows/win_io.c", "#include <stdio.h>", "#include <stdio.h>\n#include <stdarg.h>\n#include <math.h>", 1)
    layout_old = """static void ocr_layout(ocr_view_t *v) {
    RECT r;
    GetClientRect(v->hwnd, &r);
    int gap = ocr_px(v, 8), bar = ocr_px(v, 44), bh = ocr_px(v, 26);
    int x = r.right, y = r.bottom - (bar + bh) / 2;
    int w = max(1, min(ocr_px(v, 84), (r.right - 5 * gap) / 4));
    const int width[] = { w, min(ocr_px(v, 72), w), min(ocr_px(v, 104), w + gap) };
    const int ids[] = { OCR_COPY, OCR_TABLE, OCR_MD };
    for (size_t i = 0; i < ARRAYSIZE(ids); i++) {
        HWND button = GetDlgItem(v->hwnd, ids[i]);
        if (!button) continue;
        x -= gap + width[i];
        MoveWindow(button, x, y, width[i], bh, TRUE);
    }
    if (v->edit) MoveWindow(v->edit, gap, gap, max(1, r.right - gap - 1), max(1, r.bottom - bar - gap), TRUE);
}"""
    layout_new = """static void ocr_layout(ocr_view_t *v) {
    RECT r;
    GetClientRect(v->hwnd, &r);
    int gap = ocr_px(v, 8), bar = ocr_px(v, 44), bh = ocr_px(v, 26);
    int x = r.right, y = r.bottom - (bar + bh) / 2;
    if (v->diagram) {
        const int ids[] = { OCR_JSON, OCR_SAVE };
        const int widths[] = { 112, 104 };
        for (size_t i = 0; i < ARRAYSIZE(ids); ++i) {
            HWND button = GetDlgItem(v->hwnd, ids[i]);
            if (!button) continue;
            x -= gap + ocr_px(v, widths[i]);
            MoveWindow(button, x, y, ocr_px(v, widths[i]), bh, TRUE);
        }
        return;
    }
    int w = max(1, min(ocr_px(v, 84), (r.right - 5 * gap) / 4));
    const int width[] = { w, min(ocr_px(v, 72), w), min(ocr_px(v, 104), w + gap), w };
    const int ids[] = { OCR_COPY, OCR_TABLE, OCR_MD, OCR_SAVE };
    for (size_t i = 0; i < ARRAYSIZE(ids); i++) {
        HWND button = GetDlgItem(v->hwnd, ids[i]);
        if (!button) continue;
        x -= gap + width[i];
        MoveWindow(button, x, y, width[i], bh, TRUE);
    }
    if (v->edit) MoveWindow(v->edit, gap, gap, max(1, r.right - gap - 1), max(1, r.bottom - bar - gap), TRUE);
}"""
    replace(root, "src/platform/windows/win_io.c", layout_old, layout_new, 1)
    replace(root, "src/platform/windows/win_io.c",
            "            FillRect(dc, &r, GetStockObject(DC_BRUSH));\n            r.top = r.bottom - ocr_px(v, 44);",
            "            FillRect(dc, &r, GetStockObject(DC_BRUSH));\n            if (v->diagram) { td_diagram_draw(v, dc, r); EndPaint(hwnd, &ps); return 0; }\n            r.top = r.bottom - ocr_px(v, 44);", 1)
    replace(root, "src/platform/windows/win_io.c",
            "            bool copy = d->CtlID == OCR_COPY && !(d->itemState & ODS_DISABLED);",
            "            bool copy = (d->CtlID == OCR_COPY || d->CtlID == OCR_SAVE || d->CtlID == OCR_JSON) && !(d->itemState & ODS_DISABLED);", 1)

    ocr_open_prefix_old = """static void ocr_open(win_context_t *win, win_display_slot_t *slot, snip_rect_t region, const char *text, size_t len) {
    if (!win || !text || len > 16 * 1024 * 1024) return;"""
    ocr_open_prefix_new = r"""static void ocr_open(win_context_t *win, win_display_slot_t *slot, snip_rect_t region, const char *text, size_t len) {
    const char *payload = text, *export_text = NULL;
    size_t payload_len = len, export_len = 0;
    unsigned export_kind = 0;
    static const char table_marker[] = "@@TRIMP_TABLE_TSV@@";
    static const char text_marker[] = "@@TRIMP_TEXT@@";
    static const char diagram_md_marker[] = "@@TRIMP_DIAGRAM_MD@@";
    static const char diagram_json_marker[] = "@@TRIMP_DIAGRAM_JSON@@";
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
            export_len = len - (size_t)(export_text - text);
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
    replace(root, "src/platform/windows/win_io.c",
            "        source.bmiHeader = (BITMAPINFOHEADER){sizeof(BITMAPINFOHEADER), stitch_size.width, -stitch_size.height, 1, 32};",
            "        source.bmiHeader = (BITMAPINFOHEADER){ .biSize = sizeof(BITMAPINFOHEADER), .biWidth = stitch_size.width, .biHeight = -stitch_size.height, .biPlanes = 1, .biBitCount = 32, .biCompression = BI_RGB };", 1)
    replace(root, "src/platform/windows/win_io.c", ocr_open_prefix_old, ocr_open_prefix_new, 1)
    replace(root, "src/platform/windows/win_io.c",
            "    v->len = len;\n    memcpy(v->text, text, len);",
            "    v->len = payload_len;\n    v->export_kind = export_kind;\n    memcpy(v->text, payload, payload_len);\n    if (export_text && export_len) {\n        v->export_text = malloc(export_len + 1);\n        if (!v->export_text) { free(v); DestroyWindow(hwnd); return; }\n        memcpy(v->export_text, export_text, export_len);\n        v->export_text[export_len] = 0;\n        v->export_len = export_len;\n    }", 1)
    open_buttons_old = r'''        bool table = memchr(text, '\t', len) != NULL;
        static const uint16_t labels[] = {WL_COPY, WL_TABLE, WL_MARKDOWN};
        for (int i = 0; i < (table ? 3 : 1); i++) {
            HWND button = CreateWindowExW(0, L"BUTTON", win_label(label, labels[i]), WS_CHILD | WS_VISIBLE | BS_OWNERDRAW,
                0, 0, 1, 1, hwnd, (HMENU)(INT_PTR)(OCR_COPY + i), win->instance, NULL);
            if (!button) {
                DestroyWindow(hwnd);
                return;
            }
        }
        int columns = ocr_edit(v, table, false);
        if (columns < 0) {
            DestroyWindow(hwnd);
            return;
        }
        width = max(least, min(ocr_px(v, 680), columns + ocr_px(v, 40)));'''
    open_buttons_new = r'''        v->diagram = export_kind == 2 && td_parse_diagram(v);
        bool table = export_kind == 1 || memchr(payload, '\t', payload_len) != NULL;
        if (v->diagram) {
            HWND svg = CreateWindowExW(0, L"BUTTON", L"Save SVG", WS_CHILD | WS_VISIBLE | BS_OWNERDRAW,
                0, 0, 1, 1, hwnd, (HMENU)(INT_PTR)OCR_SAVE, win->instance, NULL);
            HWND json = CreateWindowExW(0, L"BUTTON", L"Save JSON", WS_CHILD | WS_VISIBLE | BS_OWNERDRAW,
                0, 0, 1, 1, hwnd, (HMENU)(INT_PTR)OCR_JSON, win->instance, NULL);
            if (!svg || !json) { DestroyWindow(hwnd); return; }
            width = ocr_px(v, 900);
        } else {
            static const uint16_t labels[] = {WL_COPY, WL_TABLE, WL_MARKDOWN};
            for (int i = 0; i < (table ? 3 : 1); i++) {
                HWND button = CreateWindowExW(0, L"BUTTON", win_label(label, labels[i]), WS_CHILD | WS_VISIBLE | BS_OWNERDRAW,
                    0, 0, 1, 1, hwnd, (HMENU)(INT_PTR)(OCR_COPY + i), win->instance, NULL);
                if (!button) { DestroyWindow(hwnd); return; }
            }
            if (!CreateWindowExW(0, L"BUTTON", L"Save", WS_CHILD | WS_VISIBLE | BS_OWNERDRAW,
                0, 0, 1, 1, hwnd, (HMENU)(INT_PTR)OCR_SAVE, win->instance, NULL)) { DestroyWindow(hwnd); return; }
            int columns = ocr_edit(v, table, false);
            if (columns < 0) { DestroyWindow(hwnd); return; }
            width = max(least, min(ocr_px(v, 680), columns + ocr_px(v, 40)));
        }'''
    replace(root, "src/platform/windows/win_io.c", open_buttons_old, open_buttons_new, 1)
    replace(root, "src/platform/windows/win_io.c",
            "        int height = max(ocr_px(v, 220), box.bottom - box.top);",
            "        int height = max(v->diagram ? ocr_px(v, 500) : ocr_px(v, 220), box.bottom - box.top);", 1)
    replace(root, "src/platform/windows/win_io.c",
            "        ShowWindow(hwnd, SW_SHOW);",
            "        if (v->diagram) SetWindowPos(hwnd, NULL, 0, 0, width, ocr_px(v, 640), SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE);\n        ShowWindow(hwnd, SW_SHOW);", 1)
    replace(root, "src/platform/windows/win_io.c",
            "        SetFocus(v->edit);",
            "        if (v->edit) SetFocus(v->edit);", 1)
    replace(root, "src/platform/windows/win_io.c",
            "                case OCR_MD: ocr_edit(v, true, !v->markdown); return 0;",
            "                case OCR_MD: ocr_edit(v, true, !v->markdown); return 0;\n                case OCR_SAVE: if (v->diagram) td_save_svg(v); else ocr_save(v); return 0;\n                case OCR_JSON: td_save_json(v); return 0;", 1)
    replace(root, "src/platform/windows/win_io.c",
            "            for (size_t i = 0; i < ARRAYSIZE(v->draft); ++i) free(v->draft[i]);\n            free(v);",
            "            for (size_t i = 0; i < ARRAYSIZE(v->draft); ++i) free(v->draft[i]);\n            free(v->export_text);\n            free(v);", 1)

    replace(root, "src/platform/windows/win_io.c",
            "    for (int i = 0; i < ARRAYSIZE(spots); ++i)",
            "    for (size_t i = 0; i < ARRAYSIZE(spots); ++i)", 1)

    (root / ".trimp-patched").write_text(BASE_COMMIT + "\nTrimp portable_standard 0.3.4\n", encoding="ascii")
    print("Trimp portable_standard source patch applied.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
