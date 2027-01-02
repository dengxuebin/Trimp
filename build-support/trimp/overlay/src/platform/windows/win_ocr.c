/* Only the OCR worker maps the optional PP-OCRv6 module. The daemon
 * owns clipboard operations, notifications and result windows. */
#include "win_platform.h"
#include "win_labels.h"
#include <stdlib.h>
#include <stdio.h>
#include <string.h>

typedef struct win_ocr_job {
    HWND daemon;
    snip_ocr_callback_t callback;
    void *user_data;
    uint32_t *pixels;
    int32_t width, height;
    bool table, notify;
    bool needs_vl;
    bool vl_attempted;
    uint8_t requested_engine, requested_task, vl_stage, vl_transport_step;
    DWORD vl_http_status, vl_winhttp_error, vl_response_bytes;
    bool vl_error_saved;
    snip_ocr_options_t options;
    char *text;
    size_t length;
    LONG done;
    HRESULT status;
    void *view;
} win_ocr_job_t;

enum {
    TRIMP_VL_STAGE_NONE,
    TRIMP_VL_STAGE_SERVER,
    TRIMP_VL_STAGE_PNG,
    TRIMP_VL_STAGE_PAYLOAD,
    TRIMP_VL_STAGE_REQUEST,
    TRIMP_VL_STAGE_HTTP,
    TRIMP_VL_STAGE_READ,
    TRIMP_VL_STAGE_REPLY
};

enum {
    TRIMP_VL_TRANSPORT_NONE,
    TRIMP_VL_TRANSPORT_SESSION,
    TRIMP_VL_TRANSPORT_TIMEOUTS,
    TRIMP_VL_TRANSPORT_CONNECT,
    TRIMP_VL_TRANSPORT_OPEN_REQUEST,
    TRIMP_VL_TRANSPORT_OPTIONS,
    TRIMP_VL_TRANSPORT_SEND,
    TRIMP_VL_TRANSPORT_RECEIVE
};

static HRESULT format_lines(win_ocr_job_t *job, char **texts, size_t *lens, snip_rect_t *rects,
                            UINT32 count, size_t total, bool table) {
    HRESULT hr = S_OK;
    size_t cap = total + (table ? (size_t)count * 64 : 0);
    job->text = (char *)malloc(cap);
    if (!job->text) hr = E_OUTOFMEMORY;
    else if (table) {
        job->length = snip_core_format_ocr_table(rects, (const char *const *)texts, lens, count, job->text, cap);
    }
    if (job->text && !job->length) {
        for (UINT32 i = 0; i < count; i++) {
            if (!lens[i]) continue;
            if (job->length) {
                job->text[job->length++] = '\r';
                job->text[job->length++] = '\n';
            }
            memcpy(job->text + job->length, texts[i], lens[i]);
            job->length += lens[i];
        }
        job->text[job->length] = 0;
    } else if (job->length) {
        /* The shared formatter emits LF. Win32 multiline edits expect CRLF. */
        size_t end = job->length;
        for (size_t i = 0; i < job->length; i++) end += job->text[i] == '\n';
        size_t i = job->length;
        job->length = end;
        job->text[end] = 0;
        while (i) {
            char c = job->text[--i];
            job->text[--end] = c;
            if (c == '\n') job->text[--end] = '\r';
        }
    }
    return hr;
}

/* The module lends UTF-8 spans for one callback. Its detector caps the
 * number of boxes at 4000. This scratch lives only on the OCR worker. */
typedef struct {
    UINT32 count;
    bool failed;
    size_t total;
    char *texts[4000];
    size_t lens[4000];
    snip_rect_t rects[4000];
} offline_lines_t;

static void __cdecl collect_line(void *ctx, int left, int top, int right, int bottom,
                                 const char *text, int bytes) {
    offline_lines_t *lines = ctx;
    if (lines->failed || bytes <= 0) return;
    UINT32 i = lines->count;
    if (i == ARRAYSIZE(lines->texts) || !(lines->texts[i] = malloc((size_t)bytes))) {
        lines->failed = true;
        return;
    }
    memcpy(lines->texts[i], text, bytes);
    lines->lens[i] = bytes;
    lines->rects[i] = (snip_rect_t){left, top, right, bottom};
    lines->total += (size_t)bytes + 2;
    lines->count++;
}

static bool table_like_boxes(const offline_lines_t *lines) {
    int row_centers[128];
    unsigned rows = 0;
    for (UINT32 i = 0; i < lines->count; ++i) {
        int ih = max(1, lines->rects[i].bottom - lines->rects[i].top);
        bool has_peer = false;
        for (UINT32 j = 0; j < lines->count; ++j) {
            if (i == j) continue;
            int jh = max(1, lines->rects[j].bottom - lines->rects[j].top);
            int overlap = min(lines->rects[i].bottom, lines->rects[j].bottom) -
                          max(lines->rects[i].top, lines->rects[j].top);
            int min_height = min(ih, jh);
            int x_gap = abs(lines->rects[i].left - lines->rects[j].left);
            if (overlap * 2 >= min_height && x_gap >= max(18, min_height)) {
                has_peer = true;
                break;
            }
        }
        if (!has_peer) continue;
        int center = (lines->rects[i].top + lines->rects[i].bottom) / 2;
        bool seen = false;
        for (unsigned row = 0; row < rows; ++row)
            if (abs(row_centers[row] - center) <= max(6, ih / 3)) { seen = true; break; }
        if (!seen && rows < ARRAYSIZE(row_centers)) row_centers[rows++] = center;
        if (rows >= 2) return true;
    }
    return false;
}

/* The offline detector does not expose per-token confidence. Treat explicit
 * equation notation and common mathematical glyphs as a reason to ask VL. */
static bool text_has_math_structure(const char *text, size_t length) {
    static const char *const glyphs[] = {
        "≤", "≥", "≠", "≈", "∑", "∫", "√", "∂", "∇", "π", "θ", "λ",
        "α", "β", "γ", "Δ", "±", "×", "÷", "∞", "→", "↔"
    };
    if (!text || !length) return false;
    for (size_t i = 0; i < ARRAYSIZE(glyphs); ++i)
        if (strstr(text, glyphs[i])) return true;
    for (const char *line = text; *line;) {
        const char *end = strpbrk(line, "\r\n");
        size_t n = end ? (size_t)(end - line) : strlen(line);
        unsigned operators = 0, alnum = 0, digits = 0;
        for (size_t i = 0; i < n; ++i) {
            unsigned char c = (unsigned char)line[i];
            if (c == '=' || c == '+' || c == '-' || c == '*' || c == '/' || c == '^' || c == '_')
                operators++;
            if ((c >= '0' && c <= '9')) digits++;
            if ((c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z'))
                alnum++;
        }
        if ((operators >= 2 && alnum >= 3) ||
            (n <= 72 && memchr(line, '=', n) && digits && alnum >= 3))
            return true;
        if (!end) break;
        line = end + 1;
    }
    return false;
}

static bool small_result_needs_vl(const win_ocr_job_t *job) {
    if (!job->text || !job->length) return true;
    if (job->width >= 320 && job->height >= 120 && job->length < 10) return true;
    if (strstr(job->text, "\xEF\xBF\xBD")) return true;
    return job->needs_vl || text_has_math_structure(job->text, job->length);
}


/* Diagram layouts often have short labels spread over several independent
 * horizontal and vertical regions rather than a repeated tabular grid. */
static bool diagram_like_boxes(const offline_lines_t *lines, int width, int height) {
    if (lines->count < 10 || width < 320 || height < 120) return false;
    unsigned x_bins[5] = {0}, y_bins[5] = {0}, short_labels = 0;
    for (UINT32 i = 0; i < lines->count; ++i) {
        if (lines->lens[i] > 48) continue;
        int cx = (lines->rects[i].left + lines->rects[i].right) / 2;
        int cy = (lines->rects[i].top + lines->rects[i].bottom) / 2;
        unsigned xb = (unsigned)min(4, max(0, (int)((int64_t)cx * 5 / width)));
        unsigned yb = (unsigned)min(4, max(0, (int)((int64_t)cy * 5 / height)));
        x_bins[xb]++;
        y_bins[yb]++;
        short_labels++;
    }
    unsigned xs = 0, ys = 0;
    for (unsigned i = 0; i < ARRAYSIZE(x_bins); ++i) {
        xs += x_bins[i] != 0;
        ys += y_bins[i] != 0;
    }
    return short_labels >= 8 && xs >= 3 && ys >= 3;
}

/* Add a stable format marker and normalize PaddleOCR-VL's HTML-like table
 * cell stream before the result reaches the native editor or clipboard. */
static void normalize_diagram_json_response(win_ocr_job_t *job) {
    if (!job || !job->text || !job->length) return;
    const char *source = job->text;
    size_t source_len = job->length;
    static const char json_marker[] = "@@TRIMP_DIAGRAM_JSON@@";
    const char *tag = strstr(source, json_marker);
    if (tag) {
        source_len -= (size_t)(tag + sizeof(json_marker) - 1 - source);
        source = tag + sizeof(json_marker) - 1;
    }

    const size_t svg_capacity = 2u << 20;
    char *svg = malloc(svg_capacity);
    if (!svg) return;
    const char *json = NULL;
    size_t json_len = 0, svg_len = 0;

    /* Accept a raw JSON object, a fenced JSON block, or a response with
     * explanatory text around it. Balance both object/array delimiters while
     * respecting quoted strings and escapes, then validate by rendering. */
    for (size_t i = 0; i < source_len && !svg_len; ++i) {
        if (source[i] != '{') continue;
        size_t objects = 0, arrays = 0, end = i;
        bool quoted = false, escaped = false, complete = false;
        for (size_t j = i; j < source_len; ++j) {
            const char ch = source[j];
            if (quoted) {
                if (escaped) escaped = false;
                else if (ch == '\\') escaped = true;
                else if (ch == '"') quoted = false;
                continue;
            }
            if (ch == '"') quoted = true;
            else if (ch == '{') ++objects;
            else if (ch == '}') {
                if (!objects) break;
                --objects;
            } else if (ch == '[') ++arrays;
            else if (ch == ']') {
                if (!arrays) break;
                --arrays;
            }
            if (!objects && !arrays) {
                end = j + 1;
                complete = true;
                break;
            }
        }
        if (!complete || end <= i || end - i > (1u << 20)) continue;
        size_t candidate_svg = snip_ocr_diagram_svg(source + i, end - i, svg, svg_capacity);
        if (candidate_svg) {
            json = source + i;
            json_len = end - i;
            svg_len = candidate_svg;
        }
    }

    if (!json || !json_len || !svg_len) {
        free(svg);
        return;
    }

    static const char prefix[] =
        "@@TRIMP_DIAGRAM_MD@@\n"
        "Diagram structure recognized. Choose SVG to export the reconstructed visual.\n"
        "@@TRIMP_DIAGRAM_JSON@@\n";
    static const char svg_tag[] = "\n@@TRIMP_DIAGRAM_SVG@@\n";
    if (sizeof(prefix) - 1 > SIZE_MAX - json_len - sizeof(svg_tag) - svg_len - 1) {
        free(svg);
        return;
    }
    size_t total = sizeof(prefix) - 1 + json_len + sizeof(svg_tag) - 1 + svg_len;
    char *combined = malloc(total + 1);
    if (!combined) {
        free(svg);
        return;
    }
    size_t at = 0;
    memcpy(combined + at, prefix, sizeof(prefix) - 1); at += sizeof(prefix) - 1;
    memcpy(combined + at, json, json_len); at += json_len;
    memcpy(combined + at, svg_tag, sizeof(svg_tag) - 1); at += sizeof(svg_tag) - 1;
    memcpy(combined + at, svg, svg_len); at += svg_len;
    combined[at] = 0;
    free(svg);
    free(job->text);
    job->text = combined;
    job->length = at;
}

static void save_diagram_raw_response(const win_ocr_job_t *job) {
    if (!job || !job->text || !job->length || job->length > (4u << 20)) return;
    WCHAR directory[MAX_PATH], path[MAX_PATH];
    DWORD chars = GetTempPathW(ARRAYSIZE(directory), directory);
    if (!chars || chars >= ARRAYSIZE(directory)) return;
    int n = _snwprintf(path, ARRAYSIZE(path) - 1,
                       L"%sTrimp-Diagram-raw-response.txt", directory);
    if (n < 0 || (size_t)n >= ARRAYSIZE(path) - 1) return;
    path[n] = 0;
    HANDLE file = CreateFileW(path, GENERIC_WRITE, FILE_SHARE_READ, NULL,
                              CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) return;
    DWORD written = 0;
    WriteFile(file, job->text, (DWORD)job->length, &written, NULL);
    CloseHandle(file);
}

static void reject_unstructured_diagram_response(win_ocr_job_t *job) {
    static const char message[] =
        "Diagram Understanding did not return a usable diagram JSON structure. "
        "The original model response was saved to %TEMP%\\Trimp-Diagram-raw-response.txt.";
    if (!job) return;
    save_diagram_raw_response(job);
    char *replacement = malloc(sizeof(message));
    if (!replacement) return;
    memcpy(replacement, message, sizeof(message));
    free(job->text);
    job->text = replacement;
    job->length = sizeof(message) - 1;
}

static void normalize_vl_output(win_ocr_job_t *job) {
    if (job->requested_task == 3) {
        normalize_diagram_json_response(job);
        /* Diagram responses must never fall through into the generic table
         * normalizer. Keep failed structured responses out of the table view. */
        if (!job->text || !strstr(job->text, "@@TRIMP_DIAGRAM_SVG@@"))
            reject_unstructured_diagram_response(job);
        return;
    }
    static const char diagram_md[] = "@@TRIMP_DIAGRAM_MD@@";
    static const char diagram_json[] = "@@TRIMP_DIAGRAM_JSON@@";
    static const char diagram_svg[] = "@@TRIMP_DIAGRAM_SVG@@";

    if (!job->text || !job->length) return;

    /* Diagram Understanding returns a Markdown explanation plus structured
     * JSON. Reconstruct the vector image locally so the output can be saved
     * as a real SVG instead of being limited to text or Mermaid source. */
    if (job->length >= sizeof(diagram_md) - 1 &&
        memcmp(job->text, diagram_md, sizeof(diagram_md) - 1) == 0) {
        char *json_tag = strstr(job->text, "\n@@TRIMP_DIAGRAM_JSON@@");
        if (json_tag) {
            const char *json = json_tag + 1 + sizeof(diagram_json) - 1;
            if (*json == '\r') ++json;
            if (*json == '\n') ++json;
            size_t json_len = job->length - (size_t)(json - job->text);
            while (json_len && (json[json_len - 1] == '\r' || json[json_len - 1] == '\n' ||
                                json[json_len - 1] == ' ' || json[json_len - 1] == '\t')) --json_len;
            if (json_len && json_len <= (1u << 20)) {
                const size_t svg_capacity = 2u << 20;
                char *svg = malloc(svg_capacity);
                size_t svg_len = svg ? snip_ocr_diagram_svg(json, json_len, svg, svg_capacity) : 0;
                if (svg_len) {
                    const size_t md_len = (size_t)(json_tag - job->text);
                    const size_t json_header_len = sizeof("\n@@TRIMP_DIAGRAM_JSON@@\n") - 1;
                    const size_t svg_header_len = sizeof("\n@@TRIMP_DIAGRAM_SVG@@\n") - 1;
                    if (md_len <= SIZE_MAX - json_header_len - json_len - svg_header_len - svg_len - 1) {
                        size_t total = md_len + json_header_len + json_len + svg_header_len + svg_len;
                        char *combined = malloc(total + 1);
                        if (combined) {
                            size_t at = 0;
                            memcpy(combined + at, job->text, md_len); at += md_len;
                            memcpy(combined + at, "\n@@TRIMP_DIAGRAM_JSON@@\n", json_header_len); at += json_header_len;
                            memcpy(combined + at, json, json_len); at += json_len;
                            memcpy(combined + at, "\n@@TRIMP_DIAGRAM_SVG@@\n", svg_header_len); at += svg_header_len;
                            memcpy(combined + at, svg, svg_len); at += svg_len;
                            combined[at] = 0;
                            free(job->text);
                            job->text = combined;
                            job->length = at;
                        }
                    }
                }
                free(svg);
            }
        }
        return;
    }

    static const char marker[] = "@@TRIMP_TABLE_TSV@@";
    bool marked = job->length >= sizeof(marker) - 1 &&
                  memcmp(job->text, marker, sizeof(marker) - 1) == 0;
    const char *src = job->text;
    size_t src_len = job->length;
    if (marked) {
        src += sizeof(marker) - 1;
        src_len -= sizeof(marker) - 1;
        if (src_len && *src == '\r') { ++src; --src_len; }
        if (src_len && *src == '\n') { ++src; --src_len; }
    } else if (!strstr(job->text, "<fcel>") && !strstr(job->text, "<nl>")) {
        return;
    }
    char *normalized = malloc(src_len + 1);
    if (!normalized) return;
    size_t n = snip_ocr_normalize_table(src, src_len, normalized, src_len);
    if (!n) {
        free(normalized);
        return;
    }
    size_t prefix = sizeof(marker) - 1;
    char *combined = malloc(prefix + 1 + n + 1);
    if (!combined) {
        free(normalized);
        return;
    }
    memcpy(combined, marker, prefix);
    combined[prefix] = '\n';
    memcpy(combined + prefix + 1, normalized, n);
    combined[prefix + 1 + n] = 0;
    free(normalized);
    free(job->text);
    job->text = combined;
    job->length = prefix + 1 + n;
}

static HRESULT offline_recognize(win_ocr_job_t *job) {
    offline_lines_t *lines = calloc(1, sizeof(*lines));
    if (!lines) return E_OUTOFMEMORY;
    HRESULT hr = E_FAIL;
    if (win_ocr_offline(job->options.engine, job->pixels, job->width, job->height, collect_line, lines) && !lines->failed) {
        job->needs_vl = table_like_boxes(lines) || diagram_like_boxes(lines, job->width, job->height);
        bool table = job->table && lines->count > 1 && lines->count <= 1024;
        hr = lines->count ? format_lines(job, lines->texts, lines->lens, lines->rects, lines->count,
                                         lines->total + 1, table) : S_FALSE;
        if (SUCCEEDED(hr) && text_has_math_structure(job->text, job->length)) job->needs_vl = true;
    } else {
        job->needs_vl = true;
    }
    for (UINT32 i = 0; i < lines->count; ++i) free(lines->texts[i]);
    free(lines);
    return hr;
}

/* The inference runtime retains a large heap after the last session exits.
 * Run it in a short-lived copy of this EXE. One unnamed mapping holds the
 * pixels and, on success, the UTF-8 result. No image is written to disk. */
typedef struct {
    DWORD width, height, table, length, model;
} exchange_t;

static size_t exchange_size(int width, int height) {
    size_t bytes = (size_t)width * height * 4;
    return max(bytes, 65536) + sizeof(exchange_t);
}

/* Keep the model warm for repeated selections, never on normal startup.
 * The daemon lends exactly one mapping and two auto-reset events. */
enum { OCR_IDLE = 30000, OCR_TIMER = 0x6f01, OCR_HINT = 0x6f02 };
static struct {
    HANDLE map, request, result, process;
    exchange_t *info;
    size_t size;
    unsigned model;
} worker;

int win_ocr_child(const char *handle) {
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX);
    char *end;
    HANDLE map = (HANDLE)(uintptr_t)strtoul(handle, &end, 10);
    HANDLE request = NULL, result = NULL;
    if (*end == ',') {
        request = (HANDLE)(uintptr_t)strtoul(end + 1, &end, 10);
        if (!request || *end != ',') return 1;
        result = (HANDLE)(uintptr_t)strtoul(end + 1, &end, 10);
        if (!result) return 1;
    }
    if (!map || *end) return 1;
    exchange_t *info = MapViewOfFile(map, FILE_MAP_WRITE, 0, 0, 0);
    MEMORY_BASIC_INFORMATION region;
    if (!info || !VirtualQuery(info, &region, sizeof(region)) ||
        region.RegionSize < sizeof(*info) + 65536) return 1;
    /* A shortcut can start the worker while the user is still choosing
     * the region. No desktop pixels leave the host until mouse-up. */
    unsigned model = info->model;
    if (model > SNIP_OCR_KOREAN) return 1;
    if (request && !win_ocr_offline(model, NULL, 0, 0, NULL, NULL)) return 1;
    do {
        if (request && WaitForSingleObject(request, OCR_IDLE + 5000) != WAIT_OBJECT_0) break;
        int w = info->width, h = info->height;
        if (request && !w) break;
        if (w <= 0 || h <= 0 || (int64_t)w * h > (1 << 28) || exchange_size(w, h) > region.RegionSize)
            return 1;
        win_ocr_job_t job = {.pixels = (uint32_t *)(info + 1), .width = w, .height = h, .table = !!info->table};
        job.options.engine = (uint8_t)model;
        if (FAILED(offline_recognize(&job)) || job.length > region.RegionSize - sizeof(*info)) return 1;
        if (job.length) memcpy(info + 1, job.text, job.length);
        info->length = (DWORD)job.length;
        free(job.text);
        if (result && !SetEvent(result)) return 1;
    } while (request);
    return 0;
}

/* The UI owns the mapping. Only process startup runs in parallel with
 * selection, and must finish before the handles can be reused or freed. */
static PTP_WORK warmup;

static void finish_warmup(void) {
    if (!warmup) return;
    WaitForThreadpoolWorkCallbacks(warmup, FALSE);
    CloseThreadpoolWork(warmup);
    warmup = NULL;
}

static void release_worker(bool wait) {
    finish_warmup();
    if (worker.process) {
        worker.info->width = 0;
        SetEvent(worker.request);
        if (wait && WaitForSingleObject(worker.process, 750) == WAIT_TIMEOUT)
            TerminateProcess(worker.process, 1);
        CloseHandle(worker.process);
    }
    if (worker.info) UnmapViewOfFile(worker.info);
    if (worker.map) CloseHandle(worker.map);
    if (worker.request) CloseHandle(worker.request);
    if (worker.result) CloseHandle(worker.result);
    memset(&worker, 0, sizeof(worker));
}

void win_ocr_stop(void) {
    release_worker(true);
}

static HRESULT launch_worker(void) {
    wchar_t app[MAX_PATH], command[MAX_PATH + 64];
    DWORD n = GetModuleFileNameW(NULL, app, MAX_PATH);
    if (!n || n >= MAX_PATH) return E_FAIL;
    HANDLE handles[] = {worker.map, worker.request, worker.result};
    wsprintfW(command, L"\"%s\" --ocr-worker=%lu,%lu,%lu", app, (DWORD)(uintptr_t)worker.map,
              (DWORD)(uintptr_t)worker.request, (DWORD)(uintptr_t)worker.result);
    STARTUPINFOEXW si = {.StartupInfo.cb = sizeof(si)};
    PROCESS_INFORMATION pi;
    SIZE_T bytes = 0;
    InitializeProcThreadAttributeList(NULL, 1, 0, &bytes);
    si.lpAttributeList = malloc(bytes);
    if (!si.lpAttributeList) return E_OUTOFMEMORY;
    bool started = false;
    if (InitializeProcThreadAttributeList(si.lpAttributeList, 1, 0, &bytes)) {
        started = UpdateProcThreadAttribute(si.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                     handles, sizeof(handles), NULL, NULL) &&
                  CreateProcessW(app, command, NULL, NULL, TRUE, EXTENDED_STARTUPINFO_PRESENT,
                                 NULL, NULL, &si.StartupInfo, &pi);
        DeleteProcThreadAttributeList(si.lpAttributeList);
    }
    free(si.lpAttributeList);
    if (!started) return E_FAIL;
    CloseHandle(pi.hThread);
    worker.process = pi.hProcess;
    return S_OK;
}

static HRESULT run_offline(win_ocr_job_t *job) {
    if (!worker.process && FAILED(launch_worker())) return E_FAIL;
    HANDLE wait[] = {worker.result, worker.process};
    if (!SetEvent(worker.request)) return E_FAIL;
    DWORD result = WaitForMultipleObjects(ARRAYSIZE(wait), wait, FALSE, 30000);
    if (result != WAIT_OBJECT_0) {
        if (result == WAIT_TIMEOUT) TerminateProcess(worker.process, 1);
        return E_FAIL;
    }
    const exchange_t *info = job->view;
    if (info->length > exchange_size(job->width, job->height) - sizeof(*info)) return E_FAIL;
    if (!info->length) return S_FALSE;
    job->text = malloc((size_t)info->length + 1);
    if (!job->text) return E_OUTOFMEMORY;
    job->length = info->length;
    memcpy(job->text, info + 1, job->length);
    job->text[job->length] = 0;
    return S_OK;
}
#include "ocr/system.h"
#include "ocr/online.h"

/* Trimp's local vision endpoint is started only when the user requests a
 * table/formula recognition. Model files stay beside the portable app. */
static HANDLE trimp_vl_process;

DWORD win_trimp_vl_port(void) {
    return 11889;
}

static bool trimp_vl_file(const char *utf8) {
    wchar_t path[2048];
    if (!utf8 || !*utf8 || !win_wide(utf8, path, ARRAYSIZE(path))) return false;
    DWORD attr = GetFileAttributesW(path);
    return attr != INVALID_FILE_ATTRIBUTES && !(attr & FILE_ATTRIBUTE_DIRECTORY);
}

bool win_trimp_vl_ready(void) {
    return trimp_vl_file(snip_core_trimp_ocr_path(0)) &&
           trimp_vl_file(snip_core_trimp_ocr_path(1)) &&
           trimp_vl_file(snip_core_trimp_ocr_path(2));
}

static bool trimp_vl_health(void) {
    HINTERNET session = WinHttpOpen(L"Trimp", WINHTTP_ACCESS_TYPE_NO_PROXY, NULL, NULL, 0);
    if (!session) return false;
    WinHttpSetTimeouts(session, 1000, 1000, 1500, 1500);
    HINTERNET connection = WinHttpConnect(session, L"127.0.0.1", (INTERNET_PORT)win_trimp_vl_port(), 0);
    HINTERNET request = connection ? WinHttpOpenRequest(connection, L"GET", L"/health", NULL, NULL, NULL, 0) : NULL;
    DWORD status = 0, size = sizeof(status);
    bool ok = request && WinHttpSendRequest(request, WINHTTP_NO_ADDITIONAL_HEADERS, 0,
                                             WINHTTP_NO_REQUEST_DATA, 0, 0, 0) &&
              WinHttpReceiveResponse(request, NULL) &&
              WinHttpQueryHeaders(request, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
                                  NULL, &status, &size, NULL) && status == 200;
    if (request) WinHttpCloseHandle(request);
    if (connection) WinHttpCloseHandle(connection);
    WinHttpCloseHandle(session);
    return ok;
}

bool win_trimp_vl_ensure_server(void) {
    if (!win_trimp_vl_ready()) return false;
    if (trimp_vl_health()) return true;
    if (trimp_vl_process) {
        DWORD code = 0;
        if (!GetExitCodeProcess(trimp_vl_process, &code) || code != STILL_ACTIVE) {
            CloseHandle(trimp_vl_process);
            trimp_vl_process = NULL;
        }
    }

    if (!trimp_vl_process) {
        wchar_t server[2048], model[2048], mmproj[2048];
        if (!win_wide(snip_core_trimp_ocr_path(0), server, ARRAYSIZE(server)) ||
            !win_wide(snip_core_trimp_ocr_path(1), model, ARRAYSIZE(model)) ||
            !win_wide(snip_core_trimp_ocr_path(2), mmproj, ARRAYSIZE(mmproj))) return false;

        /* Preserve llama-server's own MTMD/decoder diagnostics. The HTTP
         * response only reports a generic 500; the server log identifies the
         * failing image-processing or backend stage. */
        wchar_t temp[MAX_PATH], log_file[MAX_PATH];
        DWORD temp_len = GetTempPathW(ARRAYSIZE(temp), temp);
        if (!temp_len || temp_len >= ARRAYSIZE(temp)) return false;
        int log_len = _snwprintf(log_file, ARRAYSIZE(log_file) - 1,
                                 L"%sTrimp-PaddleOCR-VL-server.log", temp);
        if (log_len < 0 || (size_t)log_len >= ARRAYSIZE(log_file) - 1) return false;
        log_file[log_len] = 0;

        wchar_t command[8192];
        int written = _snwprintf(command, ARRAYSIZE(command) - 1,
            L"\"%s\" --model \"%s\" --mmproj \"%s\" --host 127.0.0.1 --port %u --ctx-size 8192 --n-gpu-layers 99 --temp 0 --jinja --threads 8 --verbose --log-colors off --log-file \"%s\"",
            server, model, mmproj, win_trimp_vl_port(), log_file);
        if (written < 0 || (size_t)written >= ARRAYSIZE(command) - 1) return false;
        command[written] = 0;

        wchar_t cwd[2048];
        lstrcpynW(cwd, server, ARRAYSIZE(cwd));
        wchar_t *slash = wcsrchr(cwd, L'\\');
        if (!slash) return false;
        *slash = 0;
        STARTUPINFOW si = { .cb = sizeof(si) };
        PROCESS_INFORMATION pi = {0};
        if (!CreateProcessW(server, command, NULL, NULL, FALSE, CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP,
                            NULL, cwd, &si, &pi)) return false;
        CloseHandle(pi.hThread);
        trimp_vl_process = pi.hProcess;
    }

    /* The model can take a while to load into VRAM. Poll health, and stop
     * early if llama-server exits rather than leaving OCR hanging. */
    for (unsigned i = 0; i < 360; ++i) {
        if (trimp_vl_health()) return true;
        DWORD code = 0;
        if (!GetExitCodeProcess(trimp_vl_process, &code) || code != STILL_ACTIVE) {
            CloseHandle(trimp_vl_process);
            trimp_vl_process = NULL;
            return false;
        }
        Sleep(500);
    }
    return false;
}

static void CALLBACK ocr_worker(PTP_CALLBACK_INSTANCE instance, void *context) {
    (void)instance;
    win_ocr_job_t *job = (win_ocr_job_t *)context;
    HWND daemon = job->daemon;
    job->status = job->options.engine == SNIP_OCR_SYSTEM ? system_recognize(job) :
                  job->options.engine >= SNIP_OCR_UMI ? online_recognize(job) : run_offline(job);
    if (job->options.engine == SNIP_OCR_TRIMP_VL && SUCCEEDED(job->status) && job->length)
        normalize_vl_output(job);
    if (job->options.engine == SNIP_OCR_SMALL && (FAILED(job->status) || small_result_needs_vl(job))) {
        char *small_text = job->text;
        size_t small_length = job->length;
        HRESULT small_status = job->status;
        snip_ocr_options_t small_options = job->options;
        job->text = NULL;
        job->length = 0;
        job->options.engine = SNIP_OCR_TRIMP_VL;
        job->options.reserved = 0; /* Full-document prompt: text + tables + formulas. */
        HRESULT vl_status = online_recognize(job);
        if (SUCCEEDED(vl_status) && job->length) {
            normalize_vl_output(job);
            free(small_text);
            job->status = vl_status;
        } else {
            free(job->text);
            job->text = small_text;
            job->length = small_length;
            job->options = small_options;
            /* Preserve a useful Small result, but never hide a VL failure
             * behind S_FALSE when the original Small result was empty. */
            job->status = small_length ? small_status : vl_status;
        }
    }
    InterlockedExchange(&job->done, 1);
    PostMessageW(daemon, WM_OCR_READY, 0, 0);
}

static const win_ocr_job_t *recognizing;

static void CALLBACK ocr_timer(HWND hwnd, UINT msg, UINT_PTR id, DWORD time) {
    (void)msg; (void)time;
    /* KillTimer cannot retract a callback already queued on the UI thread. */
    if ((recognizing != NULL) != (id == OCR_HINT) || (recognizing && !recognizing->notify)) return;
    KillTimer(hwnd, id);
    win_label_t text;
    if (id == OCR_HINT) win_ocr_notice(win_label(text, WL_RECOGNIZING), 0);
    else release_worker(false);
}

static bool reserve_worker(size_t size, unsigned model) {
    finish_warmup();
    if (worker.model != model) release_worker(false);
    if (worker.size < size || (worker.process && WaitForSingleObject(worker.process, 0) != WAIT_TIMEOUT))
        release_worker(false);
    if (!worker.info) {
        SECURITY_ATTRIBUTES sa = {sizeof(sa), NULL, TRUE};
        worker.size = max(size, 4 * 1024 * 1024);
        worker.map = CreateFileMappingW(INVALID_HANDLE_VALUE, &sa, PAGE_READWRITE, 0, (DWORD)worker.size, NULL);
        worker.request = CreateEventW(&sa, FALSE, FALSE, NULL);
        worker.result = CreateEventW(&sa, FALSE, FALSE, NULL);
        if (worker.map && worker.request && worker.result)
            worker.info = MapViewOfFile(worker.map, FILE_MAP_WRITE, 0, 0, worker.size);
    }
    if (worker.info) worker.info->model = worker.model = model;
    return worker.info != NULL;
}

static void CALLBACK start_worker(PTP_CALLBACK_INSTANCE instance, void *ctx, PTP_WORK work) {
    (void)instance;
    (void)ctx;
    (void)work;
    launch_worker(); /* A failed warmup is retried by run_offline. */
}

void win_ocr_prepare(win_context_t *win) {
    if (win->ocr_job || warmup || worker.process || !snip_core_is_capturing()) return;
    unsigned model = snip_core_ocr_options().engine;
    if (model >= SNIP_OCR_SYSTEM || !win_ocr_model_ready(model)) return;
    if (!reserve_worker(4 * 1024 * 1024, model) ||
        !SetTimer(win->daemon_hwnd, OCR_TIMER, OCR_IDLE, ocr_timer)) {
        win_ocr_stop();
        return;
    }
    warmup = CreateThreadpoolWork(start_worker, NULL, NULL);
    if (warmup) SubmitThreadpoolWork(warmup);
}

/* Copy before returning: the Zig selection is released immediately after dispatch. */
bool win_ocr_recognize_async(void *ctx,
                             const uint32_t *px,
                             int32_t w,
                             int32_t h,
                             int32_t stride,
                             snip_ocr_callback_t callback,
                             void *user_data) {
    win_context_t *win = (win_context_t *)ctx;
    if (!win || !px || !callback || w <= 0 || h <= 0 || stride < w || win->ocr_job) return false;
    if ((uint32_t)w > UINT32_MAX / 4 / (uint32_t)h) return false;
    win_ocr_job_t *job = (win_ocr_job_t *)calloc(1, sizeof(*job));
    if (!job) return false;
    job->daemon = win->daemon_hwnd;
    job->callback = callback;
    job->user_data = user_data;
    job->table = snip_core_settings().ocr_table;
    job->width = w;
    job->height = h;
    size_t size = exchange_size(w, h);
    if (size > (1u << 30) + sizeof(exchange_t)) { free(job); return false; }
    job->notify = snip_core_notices_enabled();
    if (job->notify) win_notice_anchor();
    job->options = snip_core_ocr_options();
    job->requested_engine = job->options.engine;
    job->requested_task = job->options.reserved;
    /* Explicit table/formula/diagram modes bypass Small; mode 0 remains Small-first. */
    if (job->options.reserved > 0 && job->options.reserved <= 3)
        job->options.engine = SNIP_OCR_TRIMP_VL;
    if (!win_ocr_model_ready(job->options.engine)) {
        win_label_t text;
        if (job->notify) win_ocr_notice(win_label(text, WL_INSTALL_OCR_IN_PREFERENCES_FIRST), 3000);
        free(job);
        return false;
    }
    KillTimer(job->daemon, OCR_TIMER);
    if (job->options.engine >= SNIP_OCR_SYSTEM) {
        release_worker(false);
        job->pixels = malloc((size_t)w * h * sizeof(*px));
    } else if (reserve_worker(size, job->options.engine)) {
        *worker.info = (exchange_t){w, h, job->table, 0, job->options.engine};
        job->view = worker.info;
        job->pixels = (uint32_t *)(worker.info + 1);
    }
    if (job->pixels) {
        for (int32_t y = 0; y < h; y++) {
            memcpy(job->pixels + (size_t)y * w, px + (size_t)y * stride, (size_t)w * 4);
        }
        if (TrySubmitThreadpoolCallback(ocr_worker, job, NULL)) {
            win->ocr_job = job;
            recognizing = job;
            if (job->notify) SetTimer(job->daemon, OCR_HINT, 160, ocr_timer);
            return true;
        }
    }
    win_ocr_stop();
    if (!job->view) free(job->pixels);
    free(job);
    return false;
}

/* Never treat an external window message as a pointer to a recognition result. */
void win_ocr_complete(win_context_t *win) {
    win_ocr_job_t *job = win->ocr_job;
    if (!job || !InterlockedCompareExchange(&job->done, 0, 1)) return;
    win->ocr_job = NULL;
    recognizing = NULL;
    bool panel = snip_core_ocr_pending();
    bool ok = SUCCEEDED(job->status) && job->length != 0;
    if (job->notify) {
        KillTimer(job->daemon, OCR_HINT);
        win_ocr_notice(NULL, 0);
    }
    if (!job->view) free(job->pixels);
    else if (FAILED(job->status)) win_ocr_stop();
    else if (!SetTimer(job->daemon, OCR_TIMER, OCR_IDLE, ocr_timer)) win_ocr_stop();
    int previous = snip_core_command_notices(job->notify);
    win->ocr_delivering = true;
    job->callback(ok ? job->text : "", job->length, ok, job->user_data);
    win->ocr_delivering = false;
    if (job->notify && SUCCEEDED(job->status) && job->requested_task == 3 &&
        (!job->text || !strstr(job->text, "@@TRIMP_DIAGRAM_SVG@@")))
        win_ocr_notice(L"Diagram structure unavailable; result is text only", 6000);
    snip_core_command_notices(previous);
    if (job->notify && !ok && (!panel || FAILED(job->status))) {
        if (job->vl_attempted) {
            WCHAR message[96];
            if (job->vl_stage == TRIMP_VL_STAGE_REQUEST) {
                const WCHAR *step = L"request";
                switch (job->vl_transport_step) {
                    case TRIMP_VL_TRANSPORT_SESSION: step = L"session"; break;
                    case TRIMP_VL_TRANSPORT_TIMEOUTS: step = L"timeouts"; break;
                    case TRIMP_VL_TRANSPORT_CONNECT: step = L"connect"; break;
                    case TRIMP_VL_TRANSPORT_OPEN_REQUEST: step = L"open request"; break;
                    case TRIMP_VL_TRANSPORT_OPTIONS: step = L"request options"; break;
                    case TRIMP_VL_TRANSPORT_SEND: step = L"send"; break;
                    case TRIMP_VL_TRANSPORT_RECEIVE: step = L"receive"; break;
                    default: step = L"request";
                }
                if (job->vl_winhttp_error)
                    wsprintfW(message, L"VL %s failed: WinHTTP %lu", step, job->vl_winhttp_error);
                else
                    wsprintfW(message, L"VL %s failed", step);
            } else if (job->vl_http_status) {
                if (job->vl_error_saved)
                    wsprintfW(message, L"VL HTTP %lu; see %%TEMP%%\\Trimp-PaddleOCR-VL-error.txt", job->vl_http_status);
                else
                    wsprintfW(message, L"VL HTTP %lu; error log unavailable", job->vl_http_status);
            } else {
                const WCHAR *stage = L"unknown";
                switch (job->vl_stage) {
                    case TRIMP_VL_STAGE_SERVER: stage = L"server/model startup"; break;
                    case TRIMP_VL_STAGE_PNG: stage = L"image encoding"; break;
                    case TRIMP_VL_STAGE_PAYLOAD: stage = L"request payload"; break;
                    case TRIMP_VL_STAGE_HTTP: stage = L"HTTP response"; break;
                    case TRIMP_VL_STAGE_READ: stage = L"response read"; break;
                    case TRIMP_VL_STAGE_REPLY: stage = L"response JSON"; break;
                    default: stage = L"unknown";
                }
                if (job->vl_winhttp_error)
                    wsprintfW(message, L"VL %s failed: %lu", stage, job->vl_winhttp_error);
                else
                    wsprintfW(message, L"VL %s failed", stage);
            }
            win_ocr_notice(message, 6000);
        } else if (!FAILED(job->status)) {
            WCHAR message[160];
            wsprintfW(message, L"No text: engine=%u task=%u (VL not entered)",
                      (unsigned)job->requested_engine, (unsigned)job->requested_task);
            win_ocr_notice(message, 6000);
        } else {
            win_label_t text;
            unsigned engine = job->options.engine;
            unsigned message = engine == SNIP_OCR_SYSTEM ? WL_CHECK_THE_OCR_LANGUAGE_PACK :
                               engine == SNIP_OCR_UMI ? WL_CHECK_THE_UMI_OCR_SERVICE :
                               engine >= SNIP_OCR_SPACE && engine != SNIP_OCR_TRIMP_VL ? WL_CHECK_THE_OCR_SERVICE_AND_API_KEY :
                               WL_OCR_FAILED_CHECK_THE_OCR_FILES;
            win_ocr_notice(win_label(text, message), 2200);
        }
    }
    free(job->text);
    free(job);
}
