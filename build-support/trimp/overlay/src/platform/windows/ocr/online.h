/* A provider is picked explicitly in Preferences. Never follow redirects
 * carrying a key or an image, and never use the system proxy for Umi-OCR. */
#include <winhttp.h>
#include <wincred.h>

static WCHAR *credential_name(unsigned field) {
    if (field == SNIP_FIELD_SPACE) return L"sniplite/ocr.space";
    if (field == SNIP_FIELD_VISION) return L"sniplite/vision.googleapis.com";
    return NULL;
}

static bool api_key_valid(const WCHAR *key, size_t length) {
    if (!length || length > 384) return false;
    for (size_t i = 0; i < length; ++i)
        if (key[i] < 33 || key[i] > 126) return false;
    return true;
}

bool win_ocr_key_store(unsigned field, const WCHAR *value) {
    WCHAR *name = credential_name(field);
    if (!name) return false;
    if (!value) return CredDeleteW(name, CRED_TYPE_GENERIC, 0) || GetLastError() == ERROR_NOT_FOUND;
    DWORD n = (DWORD)lstrlenW(value);
    if (!api_key_valid(value, n)) return false;
    CREDENTIALW item = {
        .Type = CRED_TYPE_GENERIC, .TargetName = name,
        .CredentialBlobSize = n * sizeof(WCHAR), .CredentialBlob = (BYTE *)value,
        .Persist = CRED_PERSIST_LOCAL_MACHINE, .UserName = L"sniplite"
    };
    return CredWriteW(&item, 0) != FALSE;
}

static bool ocr_authorize(WCHAR *out, size_t capacity, bool space) {
    CREDENTIALW *item = NULL;
    WCHAR *name = credential_name(space ? SNIP_FIELD_SPACE : SNIP_FIELD_VISION);
    if (!CredReadW(name, CRED_TYPE_GENERIC, 0, &item)) return false;
    size_t n = item->CredentialBlobSize / sizeof(WCHAR);
    bool ok = n < capacity && api_key_valid((WCHAR *)item->CredentialBlob, n);
    if (ok) {
        memcpy(out, item->CredentialBlob, n * sizeof(WCHAR));
        out[n] = 0;
    }
    SecureZeroMemory(item->CredentialBlob, item->CredentialBlobSize);
    CredFree(item);
    return ok;
}

static void trimp_vl_save_http_error(HINTERNET request, DWORD status, win_ocr_job_t *job) {
    if (!request || !job) return;
    BYTE response[16384];
    DWORD total = 0, received = 0;
    while (total < sizeof(response)) {
        received = 0;
        if (!WinHttpReadData(request, response + total, (DWORD)sizeof(response) - total, &received)) {
            if (!total) job->vl_winhttp_error = GetLastError();
            break;
        }
        if (!received) break;
        total += received;
    }
    job->vl_response_bytes = total;

    WCHAR directory[MAX_PATH], path[MAX_PATH];
    DWORD chars = GetTempPathW(ARRAYSIZE(directory), directory);
    if (!chars || chars >= ARRAYSIZE(directory)) return;
    int path_chars = _snwprintf(path, ARRAYSIZE(path) - 1,
                                L"%sTrimp-PaddleOCR-VL-error.txt", directory);
    if (path_chars < 0 || (size_t)path_chars >= ARRAYSIZE(path) - 1) return;
    path[path_chars] = 0;

    HANDLE file = CreateFileW(path, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS,
                              FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) return;
    char header[64];
    int header_bytes = snprintf(header, sizeof(header), "HTTP %lu\\r\\n", (unsigned long)status);
    DWORD written = 0;
    bool saved = header_bytes > 0 && (size_t)header_bytes < sizeof(header) &&
                 WriteFile(file, header, (DWORD)header_bytes, &written, NULL) &&
                 written == (DWORD)header_bytes;
    if (saved && total) {
        saved = WriteFile(file, response, total, &written, NULL) && written == total;
    }
    CloseHandle(file);
    job->vl_error_saved = saved;
}

static HRESULT online_recognize(win_ocr_job_t *job) {
    unsigned model = job->options.engine;
    bool umi = model == SNIP_OCR_UMI, space = model == SNIP_OCR_SPACE;
    bool local_vl = model == SNIP_OCR_TRIMP_VL;
    if (local_vl) {
        job->vl_attempted = true;
        job->vl_stage = TRIMP_VL_STAGE_SERVER;
        if (!win_trimp_vl_ensure_server()) return E_FAIL;
        job->vl_stage = TRIMP_VL_STAGE_PNG;
    }
    WCHAR ip[54];
    const snip_umi_address_t *address = &job->options.umi_ocr_address;
    if (umi) {
        if (!address->host_len || address->host_len >= ARRAYSIZE(ip) || !address->port) return E_INVALIDARG;
        for (unsigned i = 0; i < address->host_len; ++i) ip[i] = (WCHAR)address->text[i];
        ip[address->host_len] = 0;
    }
    const WCHAR *host = umi ? ip : local_vl ? L"127.0.0.1" : space ? L"api.ocr.space" : L"vision.googleapis.com";
    const WCHAR *path = umi ? L"/api/ocr" : local_vl ? L"/v1/chat/completions" : space ? L"/parse/image" : L"/v1/images:annotate";
    WCHAR headers[512] = L"Content-Type: application/json";
    if (!umi && !local_vl) {
        if (model != SNIP_OCR_VISION && !space) return E_INVALIDARG;
        if (space) lstrcpyW(headers, L"Content-Type: multipart/form-data; boundary=SnipLiteForm_72D9");
        lstrcatW(headers, space ? L"\r\napikey: " : L"\r\nX-Goog-Api-Key: ");
        unsigned used = (unsigned)lstrlenW(headers);
        if (!ocr_authorize(headers + used, ARRAYSIZE(headers) - used, space)) return E_ACCESSDENIED;
    }
    DWORD bytes = min(16u << 20, 65536u + (UINT32)job->width * job->height * 5);
    BYTE *png = malloc(bytes);
    if (!png || !win_ocr_png(job->pixels, job->width, job->height, png, &bytes)) {
        if (local_vl) job->vl_stage = TRIMP_VL_STAGE_PNG;
        free(png);
        SecureZeroMemory(headers, sizeof(headers));
        return E_FAIL;
    }
    /* Leave room for the task prompt and JSON envelope. Diagram mode needs >2 KiB. */
    size_t cap = (bytes + 2) / 3 * 4 + 8192;
    BYTE *body = malloc(cap);
    size_t length = body ? (local_vl ?
        snip_ocr_payload_ex(model, job->options.language, job->options.accurate, job->options.reserved, png, bytes, body, cap) :
        snip_ocr_payload(model, job->options.language, job->options.accurate, png, bytes, body, cap)) : 0;
    free(png);
    if (local_vl) job->vl_stage = TRIMP_VL_STAGE_PAYLOAD;
    if (!length) {
        if (local_vl) job->vl_stage = TRIMP_VL_STAGE_PAYLOAD;
        free(body);
        SecureZeroMemory(headers, sizeof(headers));
        return E_FAIL;
    }
    DWORD policy = WINHTTP_OPTION_REDIRECT_POLICY_NEVER, status = 0, size = sizeof(status);
    if (local_vl) {
        job->vl_stage = TRIMP_VL_STAGE_REQUEST;
        job->vl_transport_step = TRIMP_VL_TRANSPORT_NONE;
        job->vl_winhttp_error = 0;
    }
    HINTERNET session = WinHttpOpen(L"Trimp", (umi || local_vl) ? WINHTTP_ACCESS_TYPE_NO_PROXY :
                                    WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, NULL, NULL, 0);
    uint8_t transport_step = session ? TRIMP_VL_TRANSPORT_NONE : TRIMP_VL_TRANSPORT_SESSION;
    if (session && !WinHttpSetTimeouts(session, 5000, 5000, 15000, local_vl ? 180000 : 30000) && local_vl)
        transport_step = TRIMP_VL_TRANSPORT_TIMEOUTS;
    INTERNET_PORT port = umi ? address->port : local_vl ? (INTERNET_PORT)win_trimp_vl_port() : INTERNET_DEFAULT_HTTPS_PORT;
    HINTERNET connection = NULL;
    if (transport_step == TRIMP_VL_TRANSPORT_NONE) {
        connection = WinHttpConnect(session, host, port, 0);
        if (!connection) transport_step = TRIMP_VL_TRANSPORT_CONNECT;
    }
    HINTERNET req = NULL;
    if (transport_step == TRIMP_VL_TRANSPORT_NONE) {
        req = WinHttpOpenRequest(connection, L"POST", path, NULL, NULL, NULL,
                                 (umi || local_vl) ? 0 : WINHTTP_FLAG_SECURE);
        if (!req) transport_step = TRIMP_VL_TRANSPORT_OPEN_REQUEST;
    }
    if (transport_step == TRIMP_VL_TRANSPORT_NONE &&
        !WinHttpSetOption(req, WINHTTP_OPTION_REDIRECT_POLICY, &policy, sizeof(policy)))
        transport_step = TRIMP_VL_TRANSPORT_OPTIONS;
    if (transport_step == TRIMP_VL_TRANSPORT_NONE &&
        !WinHttpSendRequest(req, headers, (DWORD)-1, body, (DWORD)length, (DWORD)length, 0))
        transport_step = TRIMP_VL_TRANSPORT_SEND;
    if (transport_step == TRIMP_VL_TRANSPORT_NONE && !WinHttpReceiveResponse(req, NULL))
        transport_step = TRIMP_VL_TRANSPORT_RECEIVE;
    bool ok = transport_step == TRIMP_VL_TRANSPORT_NONE;
    if (!ok) {
        if (local_vl) {
            job->vl_stage = TRIMP_VL_STAGE_REQUEST;
            job->vl_transport_step = transport_step;
            job->vl_winhttp_error = GetLastError();
        }
    } else if (!WinHttpQueryHeaders(req, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
                                    NULL, &status, &size, NULL)) {
        if (local_vl) {
            job->vl_stage = TRIMP_VL_STAGE_HTTP;
            job->vl_winhttp_error = GetLastError();
        }
        ok = false;
    } else {
        if (local_vl) job->vl_http_status = status;
        if (status != 200) {
            if (local_vl) job->vl_stage = TRIMP_VL_STAGE_HTTP;
            ok = false;
        } else if (local_vl) {
            job->vl_stage = TRIMP_VL_STAGE_READ;
        }
    }
    SecureZeroMemory(headers, sizeof(headers));
    free(body);
    if (!ok && local_vl && req && status >= 400)
        trimp_vl_save_http_error(req, status, job);
    HRESULT hr = E_FAIL;
    if (ok) {
        const DWORD limit = 4u << 20;
        BYTE *json = malloc(limit);
        DWORD n = 0, got = 0;
        while (json && n < limit) {
            if (!WinHttpReadData(req, json + n, limit - n, &got)) {
                if (local_vl) {
                    job->vl_stage = TRIMP_VL_STAGE_READ;
                    job->vl_winhttp_error = GetLastError();
                }
                break;
            }
            if (!got) {
                if (local_vl) job->vl_response_bytes = n;
                job->text = malloc((size_t)n + 1);
                if (!job->text) break;
                job->length = snip_ocr_reply(model, json, n, job->text, n);
                job->text[job->length] = 0;
                if (job->length) {
                    if (local_vl) job->vl_stage = TRIMP_VL_STAGE_NONE;
                    hr = S_OK;
                } else if (local_vl) {
                    job->vl_stage = TRIMP_VL_STAGE_REPLY;
                }
                break;
            }
            n += got;
        }
        if (local_vl && n == limit && !job->length) job->vl_stage = TRIMP_VL_STAGE_READ;
        free(json);
    }
    if (req) WinHttpCloseHandle(req);
    if (connection) WinHttpCloseHandle(connection);
    if (session) WinHttpCloseHandle(session);
    return hr;
}
