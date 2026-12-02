// Test-only calibrated desktop observer. Build a GUI-subsystem executable.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#include <algorithm>
#include <array>
#include <cwctype>
#include <filesystem>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <tuple>
#include <vector>

namespace {
namespace fs = std::filesystem;
constexpr unsigned show = 1, poll = 2;

struct Handle {
    HANDLE value = nullptr;
    ~Handle() { if (value && value != INVALID_HANDLE_VALUE) CloseHandle(value); }
    Handle() = default;
    explicit Handle(HANDLE h) : value(h) {}
    Handle(const Handle&) = delete;
    Handle& operator=(const Handle&) = delete;
};

void require(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

void win(BOOL ok, const char* operation) {
    if (!ok)
        throw std::runtime_error(std::string(operation) + ": Win32 error " + std::to_string(GetLastError()));
}

std::wstring object_name(HANDLE object) {
    wchar_t name[256]{};
    win(GetUserObjectInformationW(object, UOI_NAME, name, sizeof(name), nullptr), "Read desktop or station name");
    return name;
}

std::wstring input_desktop() {
    HDESK desk = OpenInputDesktop(0, FALSE, DESKTOP_READOBJECTS);
    win(desk != nullptr, "Open input desktop read-only");
    try {
        auto name = object_name(desk);
        win(CloseDesktop(desk), "Close input desktop");
        return name;
    } catch (...) {
        CloseDesktop(desk);
        throw;
    }
}

std::wstring lower(std::wstring text) {
    std::transform(text.begin(), text.end(), text.begin(), [](wchar_t c) { return std::towlower(c); });
    return text;
}

std::string text_cell(const std::wstring& value) {
    if (value.empty()) return {};
    const int size = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, value.data(),
                                         static_cast<int>(value.size()), nullptr, 0, nullptr, nullptr);
    win(size > 0, "Encode window text");
    std::string utf8(size, '\0'), escaped;
    win(WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, value.data(), static_cast<int>(value.size()),
                            utf8.data(), size, nullptr, nullptr) == size, "Encode window text");
    for (const char c : utf8) {
        if (c == '\t') escaped += "\\t";
        else if (c == '\r') escaped += "\\r";
        else if (c == '\n') escaped += "\\n";
        else if (c == '\\') escaped += "\\\\";
        else escaped += c;
    }
    return escaped;
}

struct Window {
    unsigned channels = 0;
    std::wstring title;
};

struct Case {
    DWORD pid = 0, exit = 0, processes = 0;
    ULONGLONG elapsed = 0, console_first = 0, console_last = 0;
    std::map<std::tuple<HWND, DWORD, std::wstring>, Window> windows;
    std::map<HWND, unsigned> unknown;
    bool broken = false;
    unsigned visible = 0;
};

bool is_console(const std::wstring &name) {
    auto cls = lower(name);
    return cls == L"consolewindowclass" || cls == L"cascadia_hosting_window_class";
}

void record(Case& found, HWND hwnd, unsigned channel) {
    if (IsWindow(hwnd)) {
        SetLastError(0);
        const LONG_PTR style = GetWindowLongPtrW(hwnd, GWL_STYLE);
        if (style || GetLastError() == 0) {
            if (style & WS_CHILD) return;
            wchar_t cls[256]{}, title[512]{};
            DWORD pid = 0;
            const DWORD thread = GetWindowThreadProcessId(hwnd, &pid);
            if (thread && pid && GetClassNameW(hwnd, cls, std::size(cls))) {
                GetWindowTextW(hwnd, title, std::size(title));
                auto& known = found.windows[{hwnd, pid, cls}];
                known.channels |= channel;
                if (*title) known.title = title;
                if (is_console(cls)) {
                    const auto now = GetTickCount64();
                    if (!found.console_first) found.console_first = now;
                    found.console_last = now;
                }
                return;
            }
        }
    }
    found.unknown[hwnd] |= channel;
}

thread_local Case* current_case = nullptr;

void CALLBACK window_show(HWINEVENTHOOK, DWORD, HWND hwnd, LONG object, LONG child, DWORD, DWORD) noexcept {
    if (!current_case || !hwnd || object != OBJID_WINDOW || child != CHILDID_SELF) return;
    try { record(*current_case, hwnd, show); }
    catch (...) { current_case->broken = true; }
}

BOOL CALLBACK enumerate(HWND hwnd, LPARAM data) noexcept {
    auto& found = *reinterpret_cast<Case*>(data);
    if (!IsWindowVisible(hwnd)) return TRUE;
    try {
        ++found.visible;
        record(found, hwnd, poll);
        return TRUE;
    } catch (...) {
        found.broken = true;
        return FALSE;
    }
}

void poll_windows(HDESK desktop, Case& found) {
    MSG message;
    while (PeekMessageW(&message, nullptr, 0, 0, PM_REMOVE)) {
        require(message.message != WM_QUIT, "Observer received WM_QUIT");
        DispatchMessageW(&message);
    }
    found.visible = 0;
    SetLastError(0);
    if (!EnumDesktopWindows(desktop, enumerate, reinterpret_cast<LPARAM>(&found)) && GetLastError())
        win(FALSE, "Enumerate private desktop");
    require(!found.broken, "Observer callback did not complete");
}

void wait_for_show() {
    win(MsgWaitForMultipleObjectsEx(0, nullptr, 10, QS_ALLINPUT, MWMO_INPUTAVAILABLE) != WAIT_FAILED,
        "Wait for observer events");
}

struct Hook {
    HWINEVENTHOOK value = nullptr;
    ~Hook() {
        if (value) UnhookWinEvent(value);
        current_case = nullptr;
    }
};

Case observe(HDESK desktop, std::wstring desktop_path, const fs::path& program,
             const std::wstring& fixed_args, ULONGLONG timeout) {
    Case result;
    poll_windows(desktop, result);
    require(result.visible == 0, "Private desktop was not empty before a case");
    current_case = &result;
    Hook hook;
    hook.value = SetWinEventHook(EVENT_OBJECT_SHOW, EVENT_OBJECT_SHOW, nullptr, window_show, 0, 0,
                                 WINEVENT_OUTOFCONTEXT);
    win(hook.value != nullptr, "Register window-show hook");
    Handle job(CreateJobObjectW(nullptr, nullptr));
    win(job.value != nullptr, "Create per-case job");
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    win(SetInformationJobObject(job.value, JobObjectExtendedLimitInformation, &limits, sizeof(limits)),
        "Set kill-on-close job limit");
    STARTUPINFOW start{};
    start.cb = sizeof(start);
    start.lpDesktop = desktop_path.data();
    std::wstring command = L"\"" + program.wstring() + L"\" " + fixed_args;
    PROCESS_INFORMATION process{};
    win(CreateProcessW(program.c_str(), command.data(), nullptr, nullptr, FALSE, CREATE_SUSPENDED,
                       nullptr, program.parent_path().c_str(), &start, &process), "Launch suspended test case");
    Handle child(process.hProcess), thread(process.hThread);
    if (!AssignProcessToJobObject(job.value, child.value)) {
        const auto error = GetLastError();
        TerminateProcess(child.value, 125);
        SetLastError(error);
        win(FALSE, "Bind suspended case to its job");
    }
    win(ResumeThread(thread.value) != static_cast<DWORD>(-1), "Resume case");
    result.pid = process.dwProcessId;
    const auto started = GetTickCount64();
    JOBOBJECT_BASIC_ACCOUNTING_INFORMATION accounting{};
    for (;;) {
        poll_windows(desktop, result);
        win(QueryInformationJobObject(job.value, JobObjectBasicAccountingInformation,
                                      &accounting, sizeof(accounting), nullptr), "Read case job accounting");
        if (!accounting.ActiveProcesses) break;
        require(GetTickCount64() - started < timeout, "Timed out observing case job");
        wait_for_show();
    }
    const auto ended = GetTickCount64();
    result.elapsed = ended - started;
    result.processes = accounting.TotalProcesses;
    while (GetTickCount64() - ended < 250) {
        poll_windows(desktop, result);
        wait_for_show();
    }
    poll_windows(desktop, result);
    require(result.visible == 0, "Observed trailing visible windows after case");
    require(WaitForSingleObject(child.value, 0) == WAIT_OBJECT_0, "Case parent did not exit");
    win(GetExitCodeProcess(child.value, &result.exit), "Read case parent exit status");
    win(UnhookWinEvent(hook.value), "Unregister window-show hook");
    hook.value = nullptr;
    return result;
}

void report_case(std::ostringstream& out, const char* name, const Case& item) {
    out << "case\t" << name << '\t' << item.exit << '\t' << item.processes << '\t'
        << item.elapsed << '\t' << item.unknown.size() << '\t' << item.pid << '\t'
        << (item.console_last - item.console_first) << '\n';
    for (const auto& [key, row] : item.windows)
        out << "window\t" << name << '\t' << std::get<1>(key) << '\t' << row.channels << '\t'
            << text_cell(std::get<2>(key)) << '\t' << text_cell(row.title) << '\n';
    for (const auto& [hwnd, channels] : item.unknown)
        out << "unidentified\t" << name << '\t' << reinterpret_cast<UINT_PTR>(hwnd) << '\t' << channels << '\n';
}

using Signature = std::map<std::pair<std::wstring, std::wstring>, unsigned>;

Signature application_signature(const Case& item) {
    require(item.exit == 0 && item.unknown.empty(), "Application failed or an application window was not identified");
    Signature signature;
    unsigned main = 0;
    for (const auto& [key, row] : item.windows) {
        const auto& [hwnd, pid, cls] = key;
        require(pid == item.pid, "A window belonging to a different process appeared");
        if (lower(cls).find(L"qwindow") != std::wstring::npos && row.title.rfind(L"XAVC Writer ", 0) == 0)
            ++main;
        else
            require((cls == L"UAC_InputIndicatorOverlayWnd" || cls == L"UAC Input Indicator") &&
                    row.title.empty(), "Unexpected application window");
        ++signature[{cls, row.title}];
    }
    require(main == 1, "Application main window was not measured exactly once");
    return signature;
}

void calibrate(const Case& item, unsigned modes) {
    require(item.exit == 0 && item.processes >= 2 && item.unknown.empty(),
            "Console calibration failed or encountered unidentified windows");
    for (const auto& [key, row] : item.windows)
        if (std::get<1>(key) != item.pid && is_console(std::get<2>(key)) && (row.channels & modes) == modes)
            return;
    throw std::runtime_error("Positive console calibration was not witnessed");
}

std::wstring system_path(UINT (WINAPI* directory)(LPWSTR, UINT)) {
    wchar_t value[MAX_PATH]{};
    const auto length = directory(value, std::size(value));
    win(length && length < std::size(value), "Read Windows directory");
    return value;
}

fs::path current_executable() {
    wchar_t path[32768]{};
    const auto count = GetModuleFileNameW(nullptr, path, std::size(path));
    win(count && count < std::size(path), "Resolve observer executable");
    return path;
}

void require_subsystem(const fs::path& program, WORD subsystem) {
    Handle input(CreateFileW(program.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, 0, nullptr));
    win(input.value != INVALID_HANDLE_VALUE, "Open measured PE image");
    IMAGE_DOS_HEADER dos{};
    DWORD count = 0;
    win(ReadFile(input.value, &dos, sizeof(dos), &count, nullptr), "Read DOS header");
    require(count == sizeof(dos) && dos.e_magic == IMAGE_DOS_SIGNATURE &&
            dos.e_lfanew >= static_cast<LONG>(sizeof(dos)) && dos.e_lfanew < 1 << 20, "Invalid DOS header");
    LARGE_INTEGER offset{};
    offset.QuadPart = dos.e_lfanew;
    win(SetFilePointerEx(input.value, offset, nullptr, FILE_BEGIN), "Seek PE header");
    IMAGE_NT_HEADERS64 nt{};
    win(ReadFile(input.value, &nt, sizeof(nt), &count, nullptr), "Read PE header");
    require(count == sizeof(nt) && nt.Signature == IMAGE_NT_SIGNATURE &&
            nt.FileHeader.Machine == IMAGE_FILE_MACHINE_AMD64 &&
            nt.FileHeader.SizeOfOptionalHeader >= sizeof(nt.OptionalHeader) &&
            nt.OptionalHeader.Magic == IMAGE_NT_OPTIONAL_HDR64_MAGIC &&
            nt.OptionalHeader.Subsystem == subsystem, "Unexpected executable architecture or subsystem");
}

std::wstring quoted(const fs::path& path) {
    return L"\"" + path.wstring() + L"\"";
}

int calibration_child(const fs::path& tool, bool fast) {
    require(!GetConsoleWindow(), "Positive control parent has an inherited console");
    require(tool.is_absolute() && tool.filename() == (fast ? L"ffprobe.exe" : L"ffmpeg.exe"),
            "Unexpected calibration tool");
    require_subsystem(tool, IMAGE_SUBSYSTEM_WINDOWS_CUI);
    SECURITY_ATTRIBUTES security{sizeof(security), nullptr, TRUE};
    Handle nul(CreateFileW(L"NUL", GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, &security,
                           OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr));
    win(nul.value != INVALID_HANDLE_VALUE, "Open calibration NUL streams");
    STARTUPINFOW start{};
    start.cb = sizeof(start);
    start.dwFlags = STARTF_USESTDHANDLES;
    start.hStdInput = start.hStdOutput = start.hStdError = nul.value;
    auto command = quoted(tool) + (fast ? L" -version" :
        L" -nostdin -hide_banner -v error -re -f lavfi -i color=s=16x16:r=10:d=0.8 -f null -");
    PROCESS_INFORMATION process{};
    win(CreateProcessW(tool.c_str(), command.data(), nullptr, nullptr, TRUE, 0, nullptr,
                       tool.parent_path().c_str(), &start, &process), "Launch visible console positive control");
    Handle child(process.hProcess), thread(process.hThread);
    require(WaitForSingleObject(child.value, 12000) == WAIT_OBJECT_0, "Console positive control did not exit");
    DWORD result = 1;
    win(GetExitCodeProcess(child.value, &result), "Read calibration tool exit status");
    return static_cast<int>(result);
}

void experiment(const fs::path& app, std::ostringstream& out) {
    require(GetConsoleWindow() == nullptr, "Observer has an inherited console");
    require(lower(object_name(GetProcessWindowStation())) == L"winsta0", "Expected an interactive Windows station");
    const auto observer = current_executable();
    const auto media = app.parent_path() / L"_internal" / L"media-tools";
    const auto ffprobe = media / L"ffprobe.exe";
    const auto ffmpeg = media / L"ffmpeg.exe";
    require_subsystem(observer, IMAGE_SUBSYSTEM_WINDOWS_GUI);
    require_subsystem(app, IMAGE_SUBSYSTEM_WINDOWS_GUI);
    require_subsystem(ffprobe, IMAGE_SUBSYSTEM_WINDOWS_CUI);
    require_subsystem(ffmpeg, IMAGE_SUBSYSTEM_WINDOWS_CUI);
    const auto input = input_desktop();
    const auto original = GetThreadDesktop(GetCurrentThreadId());
    const auto name = L"XavcGuestObserve_" + std::to_wstring(GetCurrentProcessId()) + L"_" + std::to_wstring(GetTickCount64());
    HDESK desk = CreateDesktopW(name.c_str(), nullptr, nullptr, 0, MAXIMUM_ALLOWED, nullptr);
    win(desk != nullptr, "Create private desktop");
    try {
        win(SetThreadDesktop(desk), "Select private thread desktop");
        require(name != input && input_desktop() == input && object_name(GetThreadDesktop(GetCurrentThreadId())) == name,
                "Private desktop is also active for input");
        const auto sys = system_path(GetSystemDirectoryW);
        const auto windows = system_path(GetWindowsDirectoryW);
        win(SetEnvironmentVariableW(L"PATH", (sys + L";" + windows).c_str()), "Restrict child PATH");
        for (const auto* variable : {L"QT_QPA_PLATFORM", L"QT_PLUGIN_PATH", L"QT_QPA_PLATFORM_PLUGIN_PATH",
                                     L"PYTHONHOME", L"PYTHONPATH", L"XAVC_DEV_MEDIA_TOOLS"}) {
            if (!SetEnvironmentVariableW(variable, nullptr) && GetLastError() != ERROR_ENVVAR_NOT_FOUND)
                win(FALSE, "Remove child environment override");
        }
        auto measure = [&](const char* label, const fs::path& program, const std::wstring& args, ULONGLONG limit) {
            out << "begin\t" << label << '\n';
            auto item = observe(desk, L"WinSta0\\" + name, program, args, limit);
            report_case(out, label, item);
            return item;
        };
        const auto fast = L"--control-fast " + quoted(ffprobe);
        const auto slow = L"--control-slow " + quoted(ffmpeg);
        calibrate(measure("fast_before", observer, fast, 15000), show);
        calibrate(measure("slow_before", observer, slow, 15000), show | poll);
        auto baseline = measure("application_baseline", app, L"--self-test", 30000);
        require(baseline.processes == 1, "Startup baseline launched a child");
        const auto base = application_signature(baseline);
        for (const auto& [label, flag] : std::array{
                std::pair{"media_success", L"--self-test-media"},
                std::pair{"media_errors", L"--self-test-media-errors"}}) {
            auto item = measure(label, app, flag, 180000);
            require(item.processes >= 4, "Media case did not exercise enough processes");
            for (const auto& [window, count] : application_signature(item)) {
                const auto found = base.find(window);
                require(found != base.end() && count <= found->second, "Media case exceeded its window baseline");
            }
        }
        calibrate(measure("fast_after", observer, fast, 15000), show);
        calibrate(measure("slow_after", observer, slow, 15000), show | poll);
        require(input_desktop() == input, "Input desktop changed during observation");
    } catch (...) {
        SetThreadDesktop(original);
        CloseDesktop(desk);
        throw;
    }
    win(SetThreadDesktop(original), "Restore observer thread desktop");
    win(CloseDesktop(desk), "Close private desktop");
}
}

int wmain(int argc, wchar_t** argv) {
    if (argc != 3) return 2;
    const std::wstring mode(argv[1]);
    if (mode == L"--control-fast" || mode == L"--control-slow") {
        try { return calibration_child(argv[2], mode == L"--control-fast"); }
        catch (const std::exception&) { return 1; }
    }
    const fs::path app(argv[1]), report(argv[2]);
    if (!app.is_absolute() || app.filename() != L"XAVCWriter.exe" || !report.is_absolute()) return 2;
    Handle output(CreateFileW(report.c_str(), GENERIC_WRITE, FILE_SHARE_READ, nullptr, CREATE_NEW,
                             FILE_ATTRIBUTE_NORMAL, nullptr));
    if (output.value == INVALID_HANDLE_VALUE) return 2;
    std::ostringstream out;
    out << "format\txavc-native-window-observation-v1\n";
    int status = 0;
    try {
        experiment(app, out);
        out << "verified\t1\n";
    } catch (const std::exception& error) {
        out << "failure\t" << error.what() << '\n' << "verified\t0\n";
        status = 1;
    }
    const auto bytes = out.str();
    DWORD written = 0;
    if (!WriteFile(output.value, bytes.data(), static_cast<DWORD>(bytes.size()), &written, nullptr) ||
            written != bytes.size() || !FlushFileBuffers(output.value))
        return 2;
    return status;
}
