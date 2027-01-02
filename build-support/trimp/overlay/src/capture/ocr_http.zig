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
                3 => "Diagram Understanding: You are Trimp's visual diagram and chart parser. Inspect the entire image as a visual system, not merely as text. Return exactly one JSON object matching the required structure. NEVER return an empty object, empty placeholder object, or only braces. For a flowchart, process map, architecture diagram, mind map, relationship diagram or network, provide at least one node for every meaningful visible component; nodes MUST NOT be empty. Each node needs id,label,x,y; x and y are normalized 0..1 center coordinates. Include groups when useful and edges for visible connectors only. For Venn diagrams or overlapping-circle concept models, represent every visible circle as a node with shape circle, x/y at its center, and radius as a normalized fraction of the image's shorter side (0.04..0.42); use translucent circle fills so overlaps remain visible. Represent labels that are not inside a node with shape text at their own positions. Plain overlap is not an arrow: do not invent edges. For a statistical chart, use an empty nodes array and provide chart_data with chart_type bar or line, visible categories and at least one series; every series must contain a name and values aligned to categories. Include all visible labels, numeric values, units, axes, legends and headings. Put uncertain or unreadable details in notes; do not invent relationships or values. Root keys are type,title,summary,groups,nodes,edges,reading_order,chart_data,notes. For non-chart diagrams chart_data must be null. For charts categories and series must both be non-empty. No Markdown, code fences, prose outside the JSON, SVG or Mermaid.",
                else => return 0,
            };
            break :blk try std.fmt.bufPrint(&buf, "{{\"messages\":[{{\"role\":\"user\",\"content\":[{{\"type\":\"text\",\"text\":\"{s}\"}},{{\"type\":\"image_url\",\"image_url\":{{\"url\":\"data:image/png;base64,", .{prompt});
        },
        else => return 0,
    };
    const suffix: text = switch (engine) {
        4 => "\"}",
        5 => close,
        7 => if (vl_task == 3) "\"}}]}],\"temperature\":0.0,\"max_tokens\":4096,\"response_format\":{\"type\":\"json_object\"}}" else "\"}}]}],\"temperature\":0.0,\"max_tokens\":4096}",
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


// Diagram JSON is converted into a self-contained SVG locally. Model-provided
// coordinates are normalized to [0,1]; text is XML-escaped before insertion.
fn diagram_field(value: std.json.Value, key: []const u8) ?std.json.Value {
    return switch (value) {
        .object => |object| object.get(key),
        else => null,
    };
}

fn diagram_string(value: ?std.json.Value, fallback: []const u8) []const u8 {
    const item = value orelse return fallback;
    return switch (item) {
        .string => |s| s,
        else => fallback,
    };
}

fn diagram_number(value: ?std.json.Value) ?f64 {
    const item = value orelse return null;
    return switch (item) {
        .integer => |n| @as(f64, @floatFromInt(n)),
        .float => |n| n,
        else => null,
    };
}

fn diagram_append_integer(out: *std.ArrayList(u8), allocator: std.mem.Allocator, value: anytype) !void {
    const info = @typeInfo(@TypeOf(value));
    const signed = comptime switch (info) {
        .int => |integer| integer.signedness == .signed,
        else => @compileError("diagram SVG integer formatter accepts only integers"),
    };
    var negative = false;
    var magnitude: u64 = 0;
    if (signed) {
        const number: i64 = @intCast(value);
        if (number < 0) {
            negative = true;
            magnitude = @as(u64, @intCast(-(number + 1))) + 1;
        } else {
            magnitude = @intCast(number);
        }
    } else {
        magnitude = @intCast(value);
    }
    if (negative) try out.append(allocator, '-');
    var buffer: [20]u8 = undefined;
    var cursor: usize = buffer.len;
    while (magnitude != 0) {
        const digit: u8 = @intCast(magnitude % 10);
        cursor -= 1;
        buffer[cursor] = '0' + digit;
        magnitude /= 10;
    }
    if (cursor == buffer.len) {
        cursor -= 1;
        buffer[cursor] = '0';
    }
    try out.appendSlice(allocator, buffer[cursor..]);
}

fn diagram_append_value(out: *std.ArrayList(u8), allocator: std.mem.Allocator, value: anytype) !void {
    switch (@typeInfo(@TypeOf(value))) {
        .int => try diagram_append_integer(out, allocator, value),
        .pointer => try out.appendSlice(allocator, value),
        else => @compileError("diagram SVG formatter supports only integers and byte slices"),
    }
}

fn diagram_append(out: *std.ArrayList(u8), allocator: std.mem.Allocator, comptime format: []const u8, args: anytype) !void {
    var format_pos: usize = 0;
    var argument_index: usize = 0;
    while (format_pos < format.len) {
        var marker = format_pos;
        while (marker < format.len and format[marker] != '{') : (marker += 1) {}
        try out.appendSlice(allocator, format[format_pos..marker]);
        if (marker == format.len) break;

        var end_marker = marker + 1;
        while (end_marker < format.len and format[end_marker] != '}') : (end_marker += 1) {}
        if (end_marker == format.len) return error.InvalidDiagramFormat;
        const specifier = format[marker + 1 .. end_marker];
        var emitted = false;
        inline for (args, 0..) |argument, index| {
            if (argument_index == index) {
                if (specifier.len != 1 or (specifier[0] != 'd' and specifier[0] != 's'))
                    return error.InvalidDiagramFormat;
                try diagram_append_value(out, allocator, argument);
                emitted = true;
            }
        }
        if (!emitted) return error.DiagramFormatArgumentMismatch;
        argument_index += 1;
        format_pos = end_marker + 1;
    }
}

fn diagram_escape(out: *std.ArrayList(u8), allocator: std.mem.Allocator, source: []const u8) !void {
    for (source) |ch| {
        switch (ch) {
            '&' => try out.appendSlice(allocator, "&amp;"),
            '<' => try out.appendSlice(allocator, "&lt;"),
            '>' => try out.appendSlice(allocator, "&gt;"),
            '"' => try out.appendSlice(allocator, "&quot;"),
            '\'' => try out.appendSlice(allocator, "&apos;"),
            else => try out.append(allocator, ch),
        }
    }
}

const DiagramPoint = struct { x: i32, y: i32 };

fn diagram_point(node: std.json.Value, index: usize, count: usize) DiagramPoint {
    const columns: usize = @min(4, @max(1, count));
    const rows: usize = @max(1, (count + columns - 1) / columns);
    const fallback_x = (@as(f64, @floatFromInt(index % columns)) + 0.5) / @as(f64, @floatFromInt(columns));
    const fallback_y = (@as(f64, @floatFromInt(index / columns)) + 0.5) / @as(f64, @floatFromInt(rows));
    const nx = @max(0.0, @min(1.0, diagram_number(diagram_field(node, "x")) orelse fallback_x));
    const ny = @max(0.0, @min(1.0, diagram_number(diagram_field(node, "y")) orelse fallback_y));
    return .{
        .x = 96 + @as(i32, @intFromFloat(nx * 1088.0)),
        .y = 132 + @as(i32, @intFromFloat(ny * 620.0)),
    };
}

fn diagram_find_node(nodes: []const std.json.Value, id: []const u8) ?usize {
    for (nodes, 0..) |node, index| {
        if (std.mem.eql(u8, diagram_string(diagram_field(node, "id"), ""), id)) return index;
    }
    return null;
}


fn diagram_array(value: ?std.json.Value) []const std.json.Value {
    const item = value orelse return &.{};
    return switch (item) {
        .array => |array| array.items,
        else => &.{},
    };
}

fn render_diagram_chart(out: *std.ArrayList(u8), allocator: std.mem.Allocator, chart: std.json.Value) !bool {
    const categories = diagram_array(diagram_field(chart, "categories"));
    const series = diagram_array(diagram_field(chart, "series"));
    if (categories.len == 0 or categories.len > 48 or series.len == 0 or series.len > 8) return false;
    for (series) |item| {
        if (diagram_array(diagram_field(item, "values")).len != categories.len) return false;
    }

    var minimum: f64 = 0;
    var maximum: f64 = 0;
    for (series) |item| {
        for (diagram_array(diagram_field(item, "values"))) |value| {
            const number = diagram_number(value) orelse continue;
            minimum = @min(minimum, number);
            maximum = @max(maximum, number);
        }
    }
    if (maximum - minimum < 0.000001) maximum = minimum + 1;

    const left: i32 = 132;
    const right: i32 = 1000;
    const top: i32 = 132;
    const bottom: i32 = 680;
    const plot_width: f64 = @floatFromInt(right - left);
    const plot_height: f64 = @floatFromInt(bottom - top);
    const range = maximum - minimum;
    const baseline = bottom - @as(i32, @intFromFloat((0 - minimum) / range * plot_height));
    const palette = [_][]const u8{ "#3b82f6", "#0f9d80", "#d97706", "#8b5cf6", "#db5266", "#64748b", "#0891b2", "#65a30d" };

    for (0..5) |tick| {
        const fraction = @as(f64, @floatFromInt(tick)) / 4.0;
        const y = bottom - @as(i32, @intFromFloat(fraction * plot_height));
        const value = minimum + fraction * range;
        try diagram_append(out, allocator,
            "<line x1=\"{d}\" y1=\"{d}\" x2=\"{d}\" y2=\"{d}\" stroke=\"#e6ebf1\" stroke-width=\"1\"/>" ++
            "<text x=\"{d}\" y=\"{d}\" text-anchor=\"end\" font-family=\"Arial, sans-serif\" font-size=\"12\" fill=\"#64748b\">{d}</text>",
            .{ left, y, right, y, left - 14, y + 4, @as(i32, @intFromFloat(@round(value))) });
    }
    try diagram_append(out, allocator,
        "<line x1=\"{d}\" y1=\"{d}\" x2=\"{d}\" y2=\"{d}\" stroke=\"#334155\" stroke-width=\"2\"/>" ++
        "<line x1=\"{d}\" y1=\"{d}\" x2=\"{d}\" y2=\"{d}\" stroke=\"#334155\" stroke-width=\"2\"/>",
        .{ left, top, left, bottom, left, baseline, right, baseline });

    const chart_type = diagram_string(diagram_field(chart, "chart_type"), "bar");
    const band = plot_width / @as(f64, @floatFromInt(categories.len));
    if (std.ascii.eqlIgnoreCase(chart_type, "line")) {
        for (series, 0..) |item, series_index| {
            const values = diagram_array(diagram_field(item, "values"));
            const color = palette[series_index % palette.len];
            var points: std.ArrayList(u8) = .empty;
            defer points.deinit(allocator);
            for (values, 0..) |value, index| {
                const number = diagram_number(value) orelse continue;
                const x = @as(f64, @floatFromInt(left)) + band * (@as(f64, @floatFromInt(index)) + 0.5);
                const y = @as(f64, @floatFromInt(bottom)) - ((number - minimum) / range * plot_height);
                try diagram_append(&points, allocator, "{d},{d} ", .{ @as(i32, @intFromFloat(@round(x))), @as(i32, @intFromFloat(@round(y))) });
            }
            try diagram_append(out, allocator,
                "<polyline points=\"{s}\" fill=\"none\" stroke=\"{s}\" stroke-width=\"3\" stroke-linejoin=\"round\" stroke-linecap=\"round\"/>",
                .{ points.items, color });
            for (values, 0..) |value, index| {
                const number = diagram_number(value) orelse continue;
                const x = @as(f64, @floatFromInt(left)) + band * (@as(f64, @floatFromInt(index)) + 0.5);
                const y = @as(f64, @floatFromInt(bottom)) - ((number - minimum) / range * plot_height);
                try diagram_append(out, allocator,
                    "<circle cx=\"{d}\" cy=\"{d}\" r=\"5\" fill=\"{s}\" stroke=\"#fff\" stroke-width=\"2\"/>",
                    .{ @as(i32, @intFromFloat(@round(x))), @as(i32, @intFromFloat(@round(y))), color });
            }
        }
    } else {
        for (categories, 0..) |_, category_index| {
            const group_left = @as(f64, @floatFromInt(left)) + band * @as(f64, @floatFromInt(category_index));
            const group_width = band * 0.72 / @as(f64, @floatFromInt(series.len));
            for (series, 0..) |item, series_index| {
                const values = diagram_array(diagram_field(item, "values"));
                const number = diagram_number(values[category_index]) orelse continue;
                const x = group_left + band * 0.14 + group_width * @as(f64, @floatFromInt(series_index));
                const y_value = @as(f64, @floatFromInt(bottom)) - ((number - minimum) / range * plot_height);
                const y = @min(y_value, @as(f64, @floatFromInt(baseline)));
                const height = @abs(@as(f64, @floatFromInt(baseline)) - y_value);
                try diagram_append(out, allocator,
                    "<rect x=\"{d}\" y=\"{d}\" width=\"{d}\" height=\"{d}\" rx=\"3\" fill=\"{s}\"/>",
                    .{ @as(i32, @intFromFloat(@round(x))), @as(i32, @intFromFloat(@round(y))), @as(i32, @intFromFloat(@round(group_width * 0.88))), @as(i32, @intFromFloat(@round(height))), palette[series_index % palette.len] });
            }
        }
    }

    for (categories, 0..) |category, index| {
        const x = @as(f64, @floatFromInt(left)) + band * (@as(f64, @floatFromInt(index)) + 0.5);
        try diagram_append(out, allocator,
            "<text x=\"{d}\" y=\"{d}\" text-anchor=\"middle\" font-family=\"Arial, sans-serif\" font-size=\"12\" fill=\"#475569\">",
            .{ @as(i32, @intFromFloat(@round(x))), bottom + 25 });
        try diagram_escape(out, allocator, diagram_string(category, ""));
        try out.appendSlice(allocator, "</text>");
    }

    const x_label = diagram_string(diagram_field(chart, "x_axis_label"), "");
    const y_label = diagram_string(diagram_field(chart, "y_axis_label"), "");
    if (x_label.len != 0) {
        try out.appendSlice(allocator, "<text x=\"566\" y=\"758\" text-anchor=\"middle\" font-family=\"Arial, sans-serif\" font-size=\"14\" fill=\"#334155\">");
        try diagram_escape(out, allocator, x_label);
        try out.appendSlice(allocator, "</text>");
    }
    if (y_label.len != 0) {
        try out.appendSlice(allocator, "<text x=\"34\" y=\"405\" transform=\"rotate(-90 34 405)\" text-anchor=\"middle\" font-family=\"Arial, sans-serif\" font-size=\"14\" fill=\"#334155\">");
        try diagram_escape(out, allocator, y_label);
        try out.appendSlice(allocator, "</text>");
    }
    for (series, 0..) |item, index| {
        const x: i32 = 1025;
        const y: i32 = 170 + @as(i32, @intCast(index)) * 36;
        try diagram_append(out, allocator,
            "<rect x=\"{d}\" y=\"{d}\" width=\"14\" height=\"14\" rx=\"3\" fill=\"{s}\"/>" ++
            "<text x=\"{d}\" y=\"{d}\" font-family=\"Arial, sans-serif\" font-size=\"13\" fill=\"#334155\">",
            .{ x, y - 12, palette[index % palette.len], x + 22, y });
        try diagram_escape(out, allocator, diagram_string(diagram_field(item, "name"), "Series"));
        try out.appendSlice(allocator, "</text>");
    }
    return true;
}


const HierarchyNode = struct {
    label: []const u8,
    detail: []const u8,
    parent: ?usize,
    depth: usize,
    row: usize,
};

fn hierarchy_scalar(allocator: std.mem.Allocator, value: std.json.Value) ![]const u8 {
    return switch (value) {
        .string => |s| s,
        .integer => |n| try std.fmt.allocPrint(allocator, "{d}", .{n}),
        .float => |n| try std.fmt.allocPrint(allocator, "{d}", .{n}),
        .bool => |b| if (b) "true" else "false",
        else => "",
    };
}

fn hierarchy_add(
    allocator: std.mem.Allocator,
    value: std.json.Value,
    label: []const u8,
    parent: ?usize,
    depth: usize,
    nodes: *std.ArrayList(HierarchyNode),
    rows: *[12]usize,
) !void {
    if (nodes.items.len >= 160 or depth >= 12) return;
    const row = rows[depth];
    rows[depth] += 1;
    const index = nodes.items.len;
    try nodes.append(allocator, .{
        .label = label,
        .detail = try hierarchy_scalar(allocator, value),
        .parent = parent,
        .depth = depth,
        .row = row,
    });

    switch (value) {
        .object => |object| {
            var iterator = object.iterator();
            while (iterator.next()) |entry| {
                try hierarchy_add(allocator, entry.value_ptr.*, entry.key_ptr.*, index, depth + 1, nodes, rows);
            }
        },
        .array => |array| {
            for (array.items, 0..) |item, item_index| {
                const child_label = try std.fmt.allocPrint(allocator, "Item {d}", .{item_index + 1});
                try hierarchy_add(allocator, item, child_label, index, depth + 1, nodes, rows);
            }
        },
        else => {},
    }
}

fn hierarchy_position(node: HierarchyNode, max_depth: usize, row_count: usize) struct { x: i32, y: i32 } {
    const depth_count: f64 = @floatFromInt(@max(1, max_depth));
    const x = if (max_depth == 0) 640 else 112 + @as(i32, @intFromFloat(@as(f64, @floatFromInt(node.depth)) * 1056.0 / depth_count));
    const row_total: f64 = @floatFromInt(@max(1, row_count));
    const y = 120 + @as(i32, @intFromFloat((@as(f64, @floatFromInt(node.row)) + 0.5) * 640.0 / row_total));
    return .{ .x = x, .y = y };
}

fn render_hierarchical_diagram_svg(allocator: std.mem.Allocator, root: std.json.Value) ![]u8 {
    const object = switch (root) {
        .object => |value| value,
        else => return error.InvalidHierarchy,
    };
    var nodes: std.ArrayList(HierarchyNode) = .empty;
    defer nodes.deinit(allocator);
    var rows: [12]usize = @splat(0);

    var iterator = object.iterator();
    while (iterator.next()) |entry| {
        const key = entry.key_ptr.*;
        if (std.mem.eql(u8, key, "type") or std.mem.eql(u8, key, "title") or
            std.mem.eql(u8, key, "summary") or std.mem.eql(u8, key, "groups") or
            std.mem.eql(u8, key, "nodes") or std.mem.eql(u8, key, "edges") or
            std.mem.eql(u8, key, "reading_order") or std.mem.eql(u8, key, "chart_data") or
            std.mem.eql(u8, key, "notes") or std.mem.eql(u8, key, "summary_markdown") or
            std.mem.eql(u8, key, "mermaid")) continue;
        try hierarchy_add(allocator, entry.value_ptr.*, key, null, 0, &nodes, &rows);
    }
    if (nodes.items.len == 0) return error.InvalidHierarchy;

    var max_depth: usize = 0;
    for (nodes.items) |node| max_depth = @max(max_depth, node.depth);
    var out: std.ArrayList(u8) = .empty;
    errdefer out.deinit(allocator);
    try out.appendSlice(allocator,
        "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"1280\" height=\"800\" viewBox=\"0 0 1280 800\">" ++
        "<rect width=\"1280\" height=\"800\" fill=\"#ffffff\"/>" ++
        "<text x=\"640\" y=\"42\" text-anchor=\"middle\" font-family=\"Arial, sans-serif\" font-size=\"21\" font-weight=\"600\" fill=\"#172033\">Hierarchical diagram</text>"
    );

    // Draw parent-child connectors first, so they remain behind the nodes.
    for (nodes.items, 0..) |node, index| {
        const parent_index = node.parent orelse continue;
        if (parent_index >= nodes.items.len) continue;
        const parent = hierarchy_position(nodes.items[parent_index], max_depth, rows[nodes.items[parent_index].depth]);
        const child = hierarchy_position(node, max_depth, rows[node.depth]);
        const parent_width: i32 = 180;
        const child_width: i32 = 180;
        const middle_x = @divTrunc(parent.x + parent_width + child.x - child_width, 2);
        try diagram_append(&out, allocator,
            "<path d=\"M {d} {d} H {d} V {d} H {d}\" fill=\"none\" stroke=\"#8a9aab\" stroke-width=\"2\"/>",
            .{ parent.x + @divTrunc(parent_width, 2), parent.y, middle_x, child.y, child.x - @divTrunc(child_width, 2) });
        _ = index;
    }

    for (nodes.items) |node| {
        const point = hierarchy_position(node, max_depth, rows[node.depth]);
        try diagram_append(&out, allocator,
            "<rect x=\"{d}\" y=\"{d}\" width=\"180\" height=\"66\" rx=\"10\" fill=\"#edf4ff\" stroke=\"#416b9a\" stroke-width=\"2\"/>",
            .{ point.x - 90, point.y - 33 });
        try diagram_append(&out, allocator,
            "<text x=\"{d}\" y=\"{d}\" text-anchor=\"middle\" font-family=\"Arial, sans-serif\" font-size=\"14\" font-weight=\"600\" fill=\"#172033\">",
            .{ point.x, point.y + (if (node.detail.len == 0) @as(i32, 5) else @as(i32, -3)) });
        try diagram_escape(&out, allocator, node.label);
        try out.appendSlice(allocator, "</text>");
        if (node.detail.len != 0) {
            try diagram_append(&out, allocator,
                "<text x=\"{d}\" y=\"{d}\" text-anchor=\"middle\" font-family=\"Arial, sans-serif\" font-size=\"12\" fill=\"#52647a\">",
                .{ point.x, point.y + 19 });
            try diagram_escape(&out, allocator, node.detail);
            try out.appendSlice(allocator, "</text>");
        }
    }
    try out.appendSlice(allocator, "<text x=\"1240\" y=\"780\" text-anchor=\"end\" font-family=\"Arial, sans-serif\" font-size=\"11\" fill=\"#8290a2\">Generated by Trimp · verify inferred hierarchy</text></svg>");
    return out.toOwnedSlice(allocator);
}

fn render_diagram_svg(allocator: std.mem.Allocator, source: []const u8) ![]u8 {
    const root = try std.json.parseFromSliceLeaky(std.json.Value, allocator, source, .{});
    const raw_nodes = diagram_field(root, "nodes") orelse
        return render_hierarchical_diagram_svg(allocator, root);
    const nodes = switch (raw_nodes) {
        .array => |array| array.items,
        else => return error.InvalidNodes,
    };
    if (nodes.len > 300) return error.InvalidNodeCount;
    const chart_data = diagram_field(root, "chart_data");
    if (nodes.len == 0) {
        if (chart_data) |chart| {
            if (chart != .null) {
                var chart_out: std.ArrayList(u8) = .empty;
                defer chart_out.deinit(allocator);
                try chart_out.appendSlice(allocator,
                    "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"1280\" height=\"800\" viewBox=\"0 0 1280 800\"><rect width=\"1280\" height=\"800\" fill=\"#ffffff\"/>" ++
                    "<text x=\"640\" y=\"54\" text-anchor=\"middle\" font-family=\"Arial, sans-serif\" font-size=\"25\" font-weight=\"600\" fill=\"#172033\">");
                try diagram_escape(&chart_out, allocator, diagram_string(diagram_field(root, "title"), "Chart"));
                try chart_out.appendSlice(allocator, "</text>");
                if (!try render_diagram_chart(&chart_out, allocator, chart)) return error.InvalidChartData;
                try chart_out.appendSlice(allocator, "</svg>");
                return chart_out.toOwnedSlice(allocator);
            }
        }
        return render_hierarchical_diagram_svg(allocator, root);
    }

    var out: std.ArrayList(u8) = .empty;
    errdefer out.deinit(allocator);
    try out.appendSlice(allocator,
        "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"1280\" height=\"800\" viewBox=\"0 0 1280 800\">" ++
        "<defs><marker id=\"arrow\" markerWidth=\"10\" markerHeight=\"10\" refX=\"8\" refY=\"3\" orient=\"auto\" markerUnits=\"strokeWidth\"><path d=\"M0,0 L0,6 L9,3 z\" fill=\"#52647a\"/></marker></defs>" ++
        "<rect width=\"1280\" height=\"800\" fill=\"#ffffff\"/>"
    );
    const title = diagram_string(diagram_field(root, "title"), "Diagram");
    try out.appendSlice(allocator, "<text x=\"640\" y=\"54\" text-anchor=\"middle\" font-family=\"Arial, sans-serif\" font-size=\"25\" font-weight=\"600\" fill=\"#172033\">");
    try diagram_escape(&out, allocator, title);
    try out.appendSlice(allocator, "</text>");

    if (nodes.len == 0) {
        if (chart_data) |chart| {
            if (!try render_diagram_chart(&out, allocator, chart)) return error.InvalidChartData;
            try out.appendSlice(allocator, "<text x=\"1240\" y=\"780\" text-anchor=\"end\" font-family=\"Arial, sans-serif\" font-size=\"11\" fill=\"#8290a2\">Generated by Trimp · verify uncertain values</text></svg>");
            return out.toOwnedSlice(allocator);
        }
    }

    if (diagram_field(root, "groups")) |raw_groups| {
        if (raw_groups == .array) {
            for (raw_groups.array.items) |group| {
                const group_id = diagram_string(diagram_field(group, "id"), "");
                var min_x: i32 = 1280;
                var min_y: i32 = 800;
                var max_x: i32 = 0;
                var max_y: i32 = 0;
                var found = false;
                for (nodes, 0..) |node, index| {
                    if (!std.mem.eql(u8, diagram_string(diagram_field(node, "group_id"), ""), group_id)) continue;
                    const point = diagram_point(node, index, nodes.len);
                    min_x = @min(min_x, point.x);
                    min_y = @min(min_y, point.y);
                    max_x = @max(max_x, point.x);
                    max_y = @max(max_y, point.y);
                    found = true;
                }
                if (found) {
                    const gx = @max(12, min_x - 112);
                    const gy = @max(82, min_y - 62);
                    const gw = @min(1256 - gx, max_x - min_x + 224);
                    const gh = @min(690 - gy, max_y - min_y + 124);
                    try diagram_append(&out, allocator,
                        "<rect x=\"{d}\" y=\"{d}\" width=\"{d}\" height=\"{d}\" rx=\"18\" fill=\"#f8fafc\" stroke=\"#b8c5d4\" stroke-width=\"1.5\" stroke-dasharray=\"6 5\"/>" ++
                        "<text x=\"{d}\" y=\"{d}\" font-family=\"Arial, sans-serif\" font-size=\"14\" font-weight=\"600\" fill=\"#52647a\">",
                        .{ gx, gy, gw, gh, gx + 12, gy + 21 });
                    try diagram_escape(&out, allocator, diagram_string(diagram_field(group, "label"), ""));
                    try out.appendSlice(allocator, "</text>");
                }
            }
        }
    }

    // Draw Venn/circle geometry before connectors and text so every overlap
    // remains visible and labels are not obscured by later circles.
    const circle_palette = [_][]const u8{ "#3b82f6", "#0f9d80", "#d97706", "#8b5cf6" };
    for (nodes, 0..) |node, index| {
        // The model may encode visual type as "kind" rather than "shape".
        // Keep both fields equivalent so circle nodes are not skipped by the
        // later label pass without having been drawn here.
        const shape = diagram_string(diagram_field(node, "shape"),
            diagram_string(diagram_field(node, "kind"), ""));
        if (!std.ascii.eqlIgnoreCase(shape, "circle") and
            !std.ascii.eqlIgnoreCase(shape, "venn_circle")) continue;
        const point = diagram_point(node, index, nodes.len);
        const normalized_radius = diagram_number(diagram_field(node, "radius")) orelse 0.20;
        const radius = @as(i32, @intFromFloat(@round(@max(0.04, @min(0.42, normalized_radius)) * 620.0)));
        const color = circle_palette[index % circle_palette.len];
        try diagram_append(&out, allocator,
            "<circle cx=\"{d}\" cy=\"{d}\" r=\"{d}\" fill=\"{s}\" fill-opacity=\"0.20\" stroke=\"{s}\" stroke-width=\"2.5\"/>",
            .{ point.x, point.y, radius, color, color });
    }

    if (diagram_field(root, "edges")) |raw_edges| {
        if (raw_edges == .array) {
            for (raw_edges.array.items) |edge| {
                const from = diagram_string(diagram_field(edge, "from"), "");
                const to = diagram_string(diagram_field(edge, "to"), "");
                const a = diagram_find_node(nodes, from) orelse continue;
                const b = diagram_find_node(nodes, to) orelse continue;
                const pa = diagram_point(nodes[a], a, nodes.len);
                const pb = diagram_point(nodes[b], b, nodes.len);
                const direction = diagram_string(diagram_field(edge, "direction"), "forward");
                const edge_kind = diagram_string(diagram_field(edge, "kind"), "");
                const confidence = diagram_number(diagram_field(edge, "confidence")) orelse 1.0;
                const dash = if (std.ascii.eqlIgnoreCase(edge_kind, "uncertain") or
                    std.ascii.eqlIgnoreCase(edge_kind, "dashed") or confidence < 0.5)
                    " stroke-dasharray=\"7 5\"" else "";
                if (std.ascii.eqlIgnoreCase(direction, "none") or std.ascii.eqlIgnoreCase(direction, "undirected")) {
                    try diagram_append(&out, allocator,
                        "<path d=\"M {d} {d} L {d} {d}\" fill=\"none\" stroke=\"#52647a\" stroke-width=\"2.2\"{s}/>",
                        .{ pa.x, pa.y, pb.x, pb.y, dash });
                } else if (std.ascii.eqlIgnoreCase(direction, "both") or std.ascii.eqlIgnoreCase(direction, "bidirectional")) {
                    try diagram_append(&out, allocator,
                        "<path d=\"M {d} {d} L {d} {d}\" fill=\"none\" stroke=\"#52647a\" stroke-width=\"2.2\"{s} marker-start=\"url(#arrow)\" marker-end=\"url(#arrow)\"/>",
                        .{ pa.x, pa.y, pb.x, pb.y, dash });
                } else if (std.ascii.eqlIgnoreCase(direction, "backward") or std.ascii.eqlIgnoreCase(direction, "reverse")) {
                    try diagram_append(&out, allocator,
                        "<path d=\"M {d} {d} L {d} {d}\" fill=\"none\" stroke=\"#52647a\" stroke-width=\"2.2\"{s} marker-start=\"url(#arrow)\"/>",
                        .{ pa.x, pa.y, pb.x, pb.y, dash });
                } else {
                    try diagram_append(&out, allocator,
                        "<path d=\"M {d} {d} L {d} {d}\" fill=\"none\" stroke=\"#52647a\" stroke-width=\"2.2\"{s} marker-end=\"url(#arrow)\"/>",
                        .{ pa.x, pa.y, pb.x, pb.y, dash });
                }
                const edge_label = diagram_string(diagram_field(edge, "label"), "");
                if (edge_label.len != 0) {
                    try diagram_append(&out, allocator,
                        "<text x=\"{d}\" y=\"{d}\" text-anchor=\"middle\" font-family=\"Arial, sans-serif\" font-size=\"13\" fill=\"#46566b\">",
                        .{ @divTrunc(pa.x + pb.x, 2), @divTrunc(pa.y + pb.y, 2) - 8 });
                    try diagram_escape(&out, allocator, edge_label);
                    try out.appendSlice(allocator, "</text>");
                }
            }
        }
    }

    for (nodes, 0..) |node, index| {
        const point = diagram_point(node, index, nodes.len);
        const label = diagram_string(diagram_field(node, "label"), diagram_string(diagram_field(node, "id"), "Node"));
        const kind = diagram_string(diagram_field(node, "kind"), "process");
        const shape = diagram_string(diagram_field(node, "shape"), kind);
        if (std.ascii.eqlIgnoreCase(shape, "circle") or std.ascii.eqlIgnoreCase(shape, "venn_circle") or
            std.ascii.eqlIgnoreCase(shape, "text") or std.ascii.eqlIgnoreCase(shape, "annotation")) {
            // Circle geometry was drawn in a separate pass; text annotations
            // intentionally have no surrounding box.
        } else if (std.ascii.eqlIgnoreCase(shape, "decision") or std.ascii.eqlIgnoreCase(shape, "diamond")) {
            try diagram_append(&out, allocator,
                "<polygon points=\"{d},{d} {d},{d} {d},{d} {d},{d}\" fill=\"#fff7ed\" stroke=\"#c66a22\" stroke-width=\"2\"/>",
                .{ point.x, point.y - 42, point.x + 102, point.y, point.x, point.y + 42, point.x - 102, point.y });
        } else if (std.ascii.eqlIgnoreCase(shape, "start") or std.ascii.eqlIgnoreCase(shape, "end") or std.ascii.eqlIgnoreCase(shape, "ellipse")) {
            try diagram_append(&out, allocator,
                "<ellipse cx=\"{d}\" cy=\"{d}\" rx=\"92\" ry=\"38\" fill=\"#ecfdf5\" stroke=\"#21836b\" stroke-width=\"2\"/>",
                .{ point.x, point.y });
        } else if (std.ascii.eqlIgnoreCase(shape, "parallelogram")) {
            try diagram_append(&out, allocator,
                "<polygon points=\"{d},{d} {d},{d} {d},{d} {d},{d}\" fill=\"#f0f9ff\" stroke=\"#2876a8\" stroke-width=\"2\"/>",
                .{ point.x - 78, point.y - 38, point.x + 92, point.y - 38, point.x + 78, point.y + 38, point.x - 92, point.y + 38 });
        } else if (std.ascii.eqlIgnoreCase(shape, "database") or std.ascii.eqlIgnoreCase(shape, "cylinder")) {
            try diagram_append(&out, allocator,
                "<path d=\"M {d} {d} C {d} {d} {d} {d} {d} {d} L {d} {d} C {d} {d} {d} {d} {d} {d} Z M {d} {d} C {d} {d} {d} {d} {d} {d}\" fill=\"#f5f3ff\" stroke=\"#7654a5\" stroke-width=\"2\"/>",
                .{ point.x - 88, point.y - 28, point.x - 88, point.y - 48, point.x + 88, point.y - 48, point.x + 88, point.y - 28,
                   point.x + 88, point.y + 28, point.x + 88, point.y + 48, point.x - 88, point.y + 48, point.x - 88, point.y + 28,
                   point.x - 88, point.y - 28, point.x - 88, point.y - 8, point.x + 88, point.y - 8, point.x + 88, point.y - 28 });
        } else {
            try diagram_append(&out, allocator,
                "<rect x=\"{d}\" y=\"{d}\" width=\"184\" height=\"76\" rx=\"12\" fill=\"#edf4ff\" stroke=\"#416b9a\" stroke-width=\"2\"/>",
                .{ point.x - 92, point.y - 38 });
        }
        try diagram_append(&out, allocator,
            "<text x=\"{d}\" y=\"{d}\" text-anchor=\"middle\" font-family=\"Arial, sans-serif\" font-size=\"15\" fill=\"#172033\"><title>",
            .{ point.x, point.y + 5 });
        try diagram_escape(&out, allocator, label);
        try out.appendSlice(allocator, "</title>");
        try diagram_escape(&out, allocator, label);
        try out.appendSlice(allocator, "</text>");
    }
    try out.appendSlice(allocator, "<text x=\"1240\" y=\"780\" text-anchor=\"end\" font-family=\"Arial, sans-serif\" font-size=\"11\" fill=\"#8290a2\">Generated by Trimp · verify uncertain relationships</text></svg>");
    return out.toOwnedSlice(allocator);
}

pub export fn snip_ocr_diagram_svg(src: [*]const u8, size: usize, out: [*]u8, capacity: usize) callconv(.c) usize {
    if (size == 0 or size > 4 * 1024 * 1024) return 0;
    var arena = std.heap.ArenaAllocator.init(std.heap.page_allocator);
    defer arena.deinit();
    const svg = render_diagram_svg(arena.allocator(), src[0..size]) catch return 0;
    if (svg.len == 0 or svg.len > capacity) return 0;
    @memcpy(out[0..svg.len], svg);
    return svg.len;
}

test "nested semantic JSON is reconstructed as a hierarchical diagram" {
    const source =
        "{\\"The Three Circles Model\\":{" ++
        "\\"Tightening\\":{" ++
        "\\"Circle of Suffering\\":{" ++
        "\\"Muscle\\":\\"tension\\"}}}}";
    var out: [32768]u8 = undefined;
    const len = snip_ocr_diagram_svg(source.ptr, source.len, &out, out.len);
    try std.testing.expect(len > 0);
    try std.testing.expect(std.mem.startsWith(u8, out[0..len], "<svg"));
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "The Three Circles Model") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "Tightening") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "Circle of Suffering") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "Muscle") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "tension") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "<path") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "<rect") != null);
}

test "diagram JSON reconstructs an XML-safe SVG with directed connectors" {
    const source =
        "{\"title\":\"Flow & safety\",\"groups\":[{\"id\":\"g\",\"label\":\"System boundary\"}],\"nodes\":[" ++
        "{\"id\":\"a\",\"label\":\"Input <raw>\",\"group_id\":\"g\",\"shape\":\"ellipse\",\"x\":0.2,\"y\":0.4}," ++
        "{\"id\":\"b\",\"label\":\"Decision\",\"kind\":\"decision\",\"x\":0.8,\"y\":0.6}]," ++
        "\"edges\":[{\"from\":\"a\",\"to\":\"b\",\"label\":\"check\",\"direction\":\"forward\"}," ++
        "{\"from\":\"b\",\"to\":\"a\",\"label\":\"possible\",\"direction\":\"none\",\"kind\":\"uncertain\",\"confidence\":0.3}]}";
    var out: [16384]u8 = undefined;
    const len = snip_ocr_diagram_svg(source.ptr, source.len, &out, out.len);
    try std.testing.expect(len > 0);
    try std.testing.expect(std.mem.startsWith(u8, out[0..len], "<svg"));
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "Flow &amp; safety") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "Input &lt;raw&gt;") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "marker-end") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "stroke-dasharray") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "System boundary") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "<ellipse") != null);
}

test "three-circle concept diagrams preserve overlapping translucent circles" {
    const source =
        "{\"title\":\"The Three Circles Model\",\"groups\":[],\"nodes\":[" ++
        "{\"id\":\"circle_a\",\"label\":\"Purpose\",\"shape\":\"circle\",\"x\":0.42,\"y\":0.40,\"radius\":0.20}," ++
        "{\"id\":\"circle_b\",\"label\":\"People\",\"shape\":\"circle\",\"x\":0.58,\"y\":0.40,\"radius\":0.20}," ++
        "{\"id\":\"circle_c\",\"label\":\"Process\",\"shape\":\"venn_circle\",\"x\":0.50,\"y\":0.62,\"radius\":0.20}]," ++
        "\"edges\":[],\"chart_data\":null}";
    var out: [32768]u8 = undefined;
    const len = snip_ocr_diagram_svg(source.ptr, source.len, &out, out.len);
    try std.testing.expect(len > 0);
    try std.testing.expect(std.mem.startsWith(u8, out[0..len], "<svg"));
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "<circle cx=\"552\" cy=\"380\" r=\"124\"") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "<circle cx=\"727\" cy=\"380\" r=\"124\"") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "<circle cx=\"640\" cy=\"516\" r=\"124\"") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "fill-opacity=\"0.20\"") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "Purpose") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "People") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "Process") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "stroke=\"#3b82f6\"") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "stroke=\"#0f9d80\"") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "stroke=\"#d97706\"") != null);
}

test "circle kind without shape still renders circle geometry" {
    const source =
        "{\"title\":\"Circle from kind\",\"groups\":[],\"nodes\":[" ++
        "{\"id\":\"a\",\"label\":\"Circle A\",\"kind\":\"circle\",\"x\":0.5,\"y\":0.5,\"radius\":0.18}]," ++
        "\"edges\":[],\"chart_data\":null}";
    var out: [16384]u8 = undefined;
    const len = snip_ocr_diagram_svg(source.ptr, source.len, &out, out.len);
    try std.testing.expect(len > 0);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "<circle cx=\"640\" cy=\"442\" r=\"112\"") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "Circle A") != null);
}

test "diagram SVG rejects an empty diagram structure" {
    const source = "{\"title\":\"Empty\",\"nodes\":[],\"edges\":[],\"chart_data\":null}";
    var out: [16384]u8 = undefined;
    try std.testing.expectEqual(@as(usize, 0), snip_ocr_diagram_svg(source.ptr, source.len, &out, out.len));
}

test "diagram chart data reconstructs a bar chart as SVG" {
    const source =
        "{\"title\":\"Quarterly sales\",\"nodes\":[],\"edges\":[],\"chart_data\":{" ++
        "\"chart_type\":\"bar\",\"x_axis_label\":\"Quarter\",\"y_axis_label\":\"Sales\"," ++
        "\"categories\":[\"Q1\",\"Q2\",\"Q3\"],\"series\":[{\"name\":\"Revenue\",\"values\":[12,18,15]}]}}";
    var out: [32768]u8 = undefined;
    const len = snip_ocr_diagram_svg(source.ptr, source.len, &out, out.len);
    try std.testing.expect(len > 0);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "Quarterly sales") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "Revenue") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "Q2") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "<rect") != null);
}

pub export fn snip_ocr_reply(engine: u8, json: [*]const u8, size: usize, out: [*]u8, capacity: usize) callconv(.c) usize {
    if (size == 0 or size > 4 * 1024 * 1024) return 0;
    var arena = std.heap.ArenaAllocator.init(std.heap.c_allocator);
    defer arena.deinit();
    return reply(engine, json[0..size], out[0..capacity], arena.allocator()) catch 0;
}

test "Diagram VL request fits current HTTP metadata headroom without a nested schema" {
    var out: [8192]u8 = undefined;
    const png = "Test";
    const image_base64_size = encoder.calcSize(png.len);
    const len = try payload_with_vl_task(7, 0, false, 3, png, &out);
    try std.testing.expect(len > image_base64_size + 512);
    try std.testing.expect(len <= image_base64_size + 8192);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "\"response_format\":{\"type\":\"json_object\"}") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "Return exactly one JSON object matching the required structure") != null);
}

test "Diagram Understanding requests JSON and keeps strict local structure validation" {
    var out: [16384]u8 = undefined;
    const png = "Test";
    const len = try payload_with_vl_task(7, 0, false, 3, png, &out);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "\"response_format\":{\"type\":\"json_object\"}") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "at least one node for every meaningful visible component") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "categories and series must both be non-empty") != null);
    try std.testing.expect(std.mem.indexOf(u8, out[0..len], "overlapping-circle concept models") != null);
    const auto_len = try payload_with_vl_task(7, 0, false, 0, png, &out);
    try std.testing.expect(std.mem.indexOf(u8, out[0..auto_len], "\"response_format\"") == null);
}

test "PaddleOCR-VL encodes text, table, formula and diagram tasks separately" {
    var out: [4096]u8 = undefined;
    const prompts = [_]text{ "@@TRIMP_TEXT@@", "Table Recognition:", "Formula Recognition:", "Diagram Understanding:" };
    for (prompts, 0..) |prompt, task| {
        const len = try payload_with_vl_task(7, 0, false, @intCast(task), "Test", &out);
        try std.testing.expect(std.mem.indexOf(u8, out[0..len], prompt) != null);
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
