// Common wire formats. Hosts provide HTTPS and in-memory PNG encoding.
// Only a selected engine can build a payload. Never send authentication
// material to the shared core or put it in request URLs.
const std = @import("std");
const text = []const u8;
const strict = @import("../core/strict_json.zig");
const languages = [_]text{ "", "en", "zh-Hans", "zh-Hant", "ja", "ko", "fr", "de", "es" };
const space = [_]text{ "auto", "eng", "chs", "cht", "jpn", "kor", "fre", "ger", "spa" };
pub const boundary = "SnipLiteForm_72D9";
const field = "--" ++ boundary ++ "\r\nContent-Disposition: form-data; name=\"";
const close = "\r\n--" ++ boundary ++ "--\r\n";
const encoder = std.base64.standard.Encoder;

fn payload_with_vl_task(engine: u8, lang: u8, accurate: bool, vl_task: u8, png: text, out: []u8) !usize {
    if (png.len == 0 or png.len > 16 * 1024 * 1024 or lang >= languages.len) return 0;
    var buf: [4096]u8 = undefined;
    const prefix: text = switch (engine) {
        4 => "{\"options\":{\"data.format\":\"text\"},\"base64\":\"",
        5 => try std.fmt.bufPrint(&buf, field ++ "language\"\r\n\r\n{s}\r\n" ++
            field ++ "OCREngine\"\r\n\r\n{s}\r\n" ++ field ++ "base64Image\"\r\n\r\ndata:image/png;base64,", .{
            space[lang], if (accurate) "3" else "2",
        }),
        6 => try std.fmt.bufPrint(&buf, "{{\"requests\":[{{\"features\":[{{\"type\":\"{s}TEXT_DETECTION\"}}],\"imageContext\":{{\"languageHints\":[{s}{s}{s}]}},\"image\":{{\"content\":\"", .{
            if (accurate) "DOCUMENT_" else "", if (lang == 0) "" else "\"", languages[lang], if (lang == 0) "" else "\"",
        }),
        7 => blk: {
            const prompt: text = switch (vl_task) {
                0 => "You are Trimp's visual OCR and layout parser. Inspect the entire image, classify its content, and return exactly one output format without code fences. For ordinary text, start with @@TRIMP_TEXT@@ followed by faithful text in natural reading order. For a data table, start with @@TRIMP_TABLE_TSV@@ followed by plain tab-separated rows only: use literal TAB between cells, one row per line, preserve every row and column, do not output <fcel>, <lcel>, <ecel>, <nl> or Markdown pipes, merge split currency symbols with their amounts, retain the table header, and omit a decorative title outside the grid. For a flowchart, concept map, relationship diagram, or non-data visual model, return a readable Markdown summary first, starting with @@TRIMP_DIAGRAM_MD@@; include its title, groups, hierarchy, layout, arrow directions and uncertain relationships. Then output a newline and @@TRIMP_DIAGRAM_JSON@@ followed by one valid JSON object with keys type, title, groups, nodes, edges, reading_order, chart_data, notes. groups contain id,label,kind,parent_id; nodes contain id,label,group_id,x,y; x and y are normalized 0..1 image coordinates; edges contain from,to,label,direction,kind,confidence. Preserve all visible labels, never invent connections, and mark uncertain inferences in notes. For statistical charts, include data series, axes, labels and values in chart_data. Include summary_markdown and mermaid fields in the JSON when meaningful. Return only the selected marker and its corresponding content.",
                1 => "Table Recognition:",
                2 => "Formula Recognition:",
                3 => "You are a diagram reconstruction engine. Analyze the entire image as a visual graph, not as a text page. Identify the diagram type and purpose. Read every visible title, node label, symbol, legend and note. Reconstruct the real nodes and relationships: process steps, branches, decisions, hierarchy, dependencies, inputs, outputs and chart data where present. Trace each connector to its actual source and destination and preserve arrow direction. Never infer an edge from proximity alone. Return only one JSON object matching the required schema. Every node must have a stable unique id, faithful label, shape, and normalized center coordinates x and y in the inclusive range 0..1. Spread node coordinates across the image according to their actual visible positions; do not put all nodes at the same coordinate. Every edge must reference existing node ids with from and to. Use direction forward, backward, both or none. If a relation is uncertain, set direction to none and explain uncertainty in summary. Prefer a concise label over invented detail. Keep every visible node even when a connector is unclear. For charts, create nodes for the chart title, axes, legend and series as appropriate, and include explanatory links. Do not return Markdown, code fences, SVG, or prose outside the JSON object.",
                else => return 0,
            };
            break :blk try std.fmt.bufPrint(&buf, "{{\"messages\":[{{\"role\":\"user\",\"content\":[{{\"type\":\"text\",\"text\":\"{s}\"}},{{\"type\":\"image_url\",\"image_url\":{{\"url\":\"data:image/png;base64,", .{prompt});
        },
        else => return 0,
    };
    const suffix: text = switch (engine) {
        4 => "\"}",
        5 => close,
        7 => if (vl_task == 3)
            "\"}}]}],\"temperature\":0.0,\"max_tokens\":8192,\"response_format\":{\"type\":\"json_schema\",\"json_schema\":{\"name\":\"trimp_diagram\",\"strict\":true,\"schema\":{\"type\":\"object\",\"additionalProperties\":false,\"properties\":{\"type\":{\"type\":\"string\"},\"title\":{\"type\":\"string\"},\"summary\":{\"type\":\"string\"},\"nodes\":{\"type\":\"array\",\"items\":{\"type\":\"object\",\"additionalProperties\":false,\"properties\":{\"id\":{\"type\":\"string\"},\"label\":{\"type\":\"string\"},\"shape\":{\"type\":\"string\"},\"x\":{\"type\":\"number\"},\"y\":{\"type\":\"number\"}},\"required\":[\"id\",\"label\",\"shape\",\"x\",\"y\"]}},\"edges\":{\"type\":\"array\",\"items\":{\"type\":\"object\",\"additionalProperties\":false,\"properties\":{\"from\":{\"type\":\"string\"},\"to\":{\"type\":\"string\"},\"label\":{\"type\":\"string\"},\"direction\":{\"type\":\"string\"}},\"required\":[\"from\",\"to\",\"label\",\"direction\"]}}},\"required\":[\"type\",\"title\",\"summary\",\"nodes\",\"edges\"]}}}}}"
            else "\"}}]}],\"temperature\":0.0,\"max_tokens\":4096}",
        else => "\"}}]}",
    };
    const n = prefix.len + encoder.calcSize(png.len);
    if (n + suffix.len > out.len) return 0;
    @memcpy(out[0..prefix.len], prefix);
    _ = encoder.encode(out[prefix.len..n], png);
    @memcpy(out[n..][0..suffix.len], suffix);
    return n + suffix.len;
}

fn payload(engine: u8, lang: u8, accurate: bool, png: text, out: []u8) !usize {
    return payload_with_vl_task(engine, lang, accurate, if (accurate) 2 else 1, png, out);
}

fn reply(engine: u8, json: text, out: []u8, allocator: std.mem.Allocator) !usize {
    const result: text = switch (engine) {
        4 => blk: {
            const Umi = struct { code: strict.Size, data: strict.Text };
            const res = try std.json.parseFromSliceLeaky(Umi, allocator, json, .{ .ignore_unknown_fields = true });
            if (res.code.bytes != 100) return 0;
            break :blk res.data.bytes;
        },
        5 => blk: {
            const Space = struct { ParsedResults: []const struct { ParsedText: strict.Text }, IsErroredOnProcessing: bool };
            const res = try std.json.parseFromSliceLeaky(Space, allocator, json, .{ .ignore_unknown_fields = true });
            if (res.IsErroredOnProcessing or res.ParsedResults.len != 1) return 0;
            break :blk res.ParsedResults[0].ParsedText.bytes;
        },
        6 => blk: {
            const Vision = struct { responses: []const struct { fullTextAnnotation: struct { text: strict.Text } } };
            const res = try std.json.parseFromSliceLeaky(Vision, allocator, json, .{ .ignore_unknown_fields = true });
            if (res.responses.len != 1) return 0;
            break :blk res.responses[0].fullTextAnnotation.text.bytes;
        },
        7 => blk: {
            const Chat = struct { choices: []const struct { message: struct { content: strict.Text } } };
            const res = try std.json.parseFromSliceLeaky(Chat, allocator, json, .{ .ignore_unknown_fields = true });
            if (res.choices.len == 0) return 0;
            break :blk res.choices[0].message.content.bytes;
        },
        else => return 0,
    };
    if (result.len > out.len or std.mem.indexOfScalar(u8, result, 0) != null) return 0;
    @memcpy(out[0..result.len], result);
    return result.len;
}

pub export fn snip_ocr_payload(engine: u8, lang: u8, accurate: bool, png: [*]const u8, size: usize, out: [*]u8, capacity: usize) callconv(.c) usize {
    return payload(engine, lang, accurate, png[0..size], out[0..capacity]) catch 0;
}

pub export fn snip_ocr_payload_ex(engine: u8, lang: u8, accurate: bool, vl_task: u8, png: [*]const u8, size: usize, out: [*]u8, capacity: usize) callconv(.c) usize {
    return payload_with_vl_task(engine, lang, accurate, vl_task, png[0..size], out[0..capacity]) catch 0;
}

pub export fn snip_ocr_reply(engine: u8, json: [*]const u8, size: usize, out: [*]u8, capacity: usize) callconv(.c) usize {
    if (size == 0 or size > 4 * 1024 * 1024) return 0;
    var arena = std.heap.ArenaAllocator.init(std.heap.c_allocator);
    defer arena.deinit();
    return reply(engine, json[0..size], out[0..capacity], arena.allocator()) catch 0;
}

test "PaddleOCR-VL encodes text, table, formula and diagram tasks separately" {
    var out: [4096]u8 = undefined;
    const prompts = [_]text{ "@@TRIMP_TEXT@@", "Table Recognition:", "Formula Recognition:", "diagram reconstruction engine" };
    for (prompts, 0..) |prompt, task| {
        const len = try payload_with_vl_task(7, 0, false, @intCast(task), "Test", &out);
        try std.testing.expect(std.mem.indexOf(u8, out[0..len], prompt) != null);
        if (task == 3) try std.testing.expect(std.mem.indexOf(u8, out[0..len], "\"response_format\":{\"type\":\"json_schema\"") != null);
        const parsed = try std.json.parseFromSlice(std.json.Value, std.testing.allocator, out[0..len], .{});
        parsed.deinit();
    }
}

test "OCR services encode identical image data, reject failed and malformed replies" {
    var out: [512]u8 = undefined;
    for ([_]u8{ 4, 5, 6, 7 }) |engine| {
        const len = try payload(engine, 4, true, "Test", &out);
        try std.testing.expect(std.mem.indexOf(u8, out[0..len], "VGVzdA==") != null);
        if (engine != 5) {
            const parsed = try std.json.parseFromSlice(std.json.Value, std.testing.allocator, out[0..len], .{});
            parsed.deinit();
        }
        try std.testing.expectEqual(0, try payload(engine, 0, false, "Test", out[0..3]));
        try std.testing.expectEqual(0, snip_ocr_reply(engine, "{}", 2, &out, out.len));
    }
    const replies = [_]text{
        "{\"code\":100,\"data\":\"ok\"}",
        "{\"ParsedResults\":[{\"ParsedText\":\"ok\"}],\"IsErroredOnProcessing\":false}",
        "{\"responses\":[{\"fullTextAnnotation\":{\"text\":\"ok\"}}]}",
        "{\"choices\":[{\"message\":{\"content\":\"ok\"}}]}",
    };
    for (replies, 4..) |response, id| {
        const len = snip_ocr_reply(@intCast(id), response.ptr, response.len, &out, out.len);
        try std.testing.expectEqualStrings("ok", out[0..len]);
    }
}


// Normalize PaddleOCR-VL's structural table tokens to real TSV. Empty layout
// cells are discarded, row boundaries are retained, and split currency cells
// such as "$" + "106,010" are joined before CSV export.
fn normalize_paddle_table(allocator: std.mem.Allocator, source: text) ![]u8 {
    if (std.mem.indexOf(u8, source, "<fcel>") == null and
        std.mem.indexOf(u8, source, "<nl>") == null)
        return allocator.dupe(u8, source);

    var out: std.ArrayList(u8) = .empty;
    errdefer out.deinit(allocator);
    var i: usize = 0;
    var row_start = true;
    var cell_start: usize = 0;
    while (i < source.len) {
        if (std.mem.startsWith(u8, source[i..], "<nl>")) {
            try out.append(allocator, '\n');
            row_start = true;
            cell_start = out.items.len;
            i += 4;
        } else if (std.mem.startsWith(u8, source[i..], "<fcel>")) {
            const previous = out.items[cell_start..];
            const merge_currency = previous.len == 1 and previous[0] == '$';
            if (!row_start and !merge_currency) try out.append(allocator, '\t');
            row_start = false;
            cell_start = out.items.len;
            i += 6;
        } else if (std.mem.startsWith(u8, source[i..], "<lcel>") or
                   std.mem.startsWith(u8, source[i..], "<ecel>")) {
            i += 6;
        } else {
            const ch = source[i];
            if (ch == '\r' and i + 1 < source.len and source[i + 1] == '\n') {
                try out.append(allocator, '\n');
                row_start = true;
                cell_start = out.items.len;
                i += 2;
            } else {
                try out.append(allocator, ch);
                if (ch == '\n') {
                    row_start = true;
                    cell_start = out.items.len;
                }
                i += 1;
            }
        }
    }

    const normalized = try out.toOwnedSlice(allocator);
    // Table titles and empty layout rows can precede the actual grid. Start
    // at the first row with a column separator so they do not become CSV data.
    var line_start: usize = 0;
    while (line_start < normalized.len) {
        var line_end = line_start;
        while (line_end < normalized.len and normalized[line_end] != '\n') : (line_end += 1) {}
        if (std.mem.indexOfScalar(u8, normalized[line_start..line_end], '\t') != null) {
            const result = try allocator.dupe(u8, normalized[line_start..]);
            allocator.free(normalized);
            return result;
        }
        line_start = if (line_end < normalized.len) line_end + 1 else normalized.len;
    }
    return normalized;
}

pub export fn snip_ocr_normalize_table(src: [*]const u8, size: usize, out: [*]u8, capacity: usize) callconv(.c) usize {
    if (size == 0 or size > 16 * 1024 * 1024) return 0;
    var arena = std.heap.ArenaAllocator.init(std.heap.page_allocator);
    defer arena.deinit();
    const normalized = normalize_paddle_table(arena.allocator(), src[0..size]) catch return 0;
    if (normalized.len == 0 or normalized.len > capacity) return 0;
    @memcpy(out[0..normalized.len], normalized);
    return normalized.len;
}

test "PaddleOCR-VL cell tokens become TSV and split currency cells are joined" {
    const source = "WCM Analytics Employee Database<lcel><lcel><nl><ecel><ecel><nl>" ++
        "<fcel>Employee ID<fcel>First Name<fcel>Current Salary<ecel><nl>" ++
        "<fcel>1102<fcel>Vanesa<fcel>$<fcel>106,010<nl>";
    const actual = try normalize_paddle_table(std.testing.allocator, source);
    defer std.testing.allocator.free(actual);
    try std.testing.expectEqualStrings(
        "Employee ID\tFirst Name\tCurrent Salary\n1102\tVanesa\t$106,010\n",
        actual,
    );
}
