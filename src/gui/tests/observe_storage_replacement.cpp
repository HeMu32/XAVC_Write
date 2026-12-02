// Native test instrument. No disk management and no application deployment.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>

#include <algorithm>
#include <array>
#include <cstdint>
#include <iostream>
#include <regex>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
constexpr DWORD shared = FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE;
constexpr DWORD read_flags = FILE_FLAG_OPEN_REPARSE_POINT;
constexpr wchar_t marker_name[] = L"XAVC-SYNTHETIC-LAB.tag";
constexpr char old_data[] = "XAVC synthetic original\n";
constexpr char new_data[] = "XAVC synthetic incoming\n";

struct Handle {
    HANDLE value;
    explicit Handle(HANDLE h) : value(h) {}
    ~Handle() { if (value && value != INVALID_HANDLE_VALUE) CloseHandle(value); }
    Handle(const Handle&) = delete;
    Handle& operator=(const Handle&) = delete;
};

void require(bool valid, const char* message) {
    if (!valid) throw std::runtime_error(message);
}

void win(BOOL ok, const char* what) {
    if (!ok) {
        const auto error = GetLastError();
        throw std::runtime_error(std::string(what) + ": Win32 " + std::to_string(error));
    }
}

std::string hex(const BYTE* data, size_t length) {
    static const char digits[] = "0123456789abcdef";
    std::string result;
    for (size_t i = 0; i < length; ++i) {
        result += digits[data[i] >> 4];
        result += digits[data[i] & 15];
    }
    return result;
}

std::string hex_number(ULONGLONG value, unsigned count) {
    std::array<BYTE, 8> bytes{};
    for (unsigned i = 0; i < count; ++i) {
        bytes[count - i - 1] = static_cast<BYTE>(value);
        value >>= 8;
    }
    return hex(bytes.data(), count);
}

std::wstring wide(const std::string& ascii) { return {ascii.begin(), ascii.end()}; }

std::string utf8(const std::wstring& input) {
    if (input.empty()) return {};
    const auto length = static_cast<int>(input.size());
    const int count = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, input.data(), length,
                                          nullptr, 0, nullptr, nullptr);
    win(count > 0, "Encode evidence UTF-8");
    std::string result(count, '\0');
    win(WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, input.data(), length,
                            result.data(), count, nullptr, nullptr) == count, "Encode evidence UTF-8");
    return result;
}

std::string sha256(const std::string& data) {
    struct Algorithm {
        BCRYPT_ALG_HANDLE value = nullptr;
        ~Algorithm() { if (value) BCryptCloseAlgorithmProvider(value, 0); }
    } algorithm;
    require(BCryptOpenAlgorithmProvider(&algorithm.value, BCRYPT_SHA256_ALGORITHM, nullptr, 0) >= 0,
            "Open SHA-256 provider");
    struct Hash {
        BCRYPT_HASH_HANDLE value = nullptr;
        ~Hash() { if (value) BCryptDestroyHash(value); }
    } hash;
    require(BCryptCreateHash(algorithm.value, &hash.value, nullptr, 0, nullptr, 0, 0) >= 0,
            "Create SHA-256 state");
    std::array<BYTE, 32> digest{};
    require(BCryptHashData(hash.value, reinterpret_cast<PUCHAR>(const_cast<char*>(data.data())),
                          static_cast<ULONG>(data.size()), 0) >= 0 &&
            BCryptFinishHash(hash.value, digest.data(), static_cast<ULONG>(digest.size()), 0) >= 0,
            "Compute SHA-256");
    return hex(digest.data(), digest.size());
}

bool same_path(const std::wstring& a, const std::wstring& b) {
    return CompareStringOrdinal(a.c_str(), -1, b.c_str(), -1, TRUE) == CSTR_EQUAL;
}

void verify_handle(HANDLE handle, const std::wstring& expected) {
    wchar_t path[2048]{};
    const auto length = GetFinalPathNameByHandleW(handle, path, std::size(path),
                                                 FILE_NAME_NORMALIZED | VOLUME_NAME_GUID);
    win(length && length < std::size(path), "Resolve canonical volume path");
    require(same_path(path, expected), "Handle resolves outside the expected canonical path");
    require(GetFileType(handle) == FILE_TYPE_DISK, "Expected a disk filesystem handle");
}

DWORD attributes(const std::wstring& path) {
    const auto value = GetFileAttributesW(path.c_str());
    win(value != INVALID_FILE_ATTRIBUTES, "Read fixture path attributes");
    require(!(value & FILE_ATTRIBUTE_REPARSE_POINT), "Reparse-point fixture path");
    return value;
}

struct DirectoryPin {
    Handle handle;
    explicit DirectoryPin(const std::wstring& path)
        : handle(CreateFileW(path.c_str(), FILE_READ_ATTRIBUTES, FILE_SHARE_READ | FILE_SHARE_WRITE,
                             nullptr, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS | read_flags, nullptr)) {
        win(handle.value != INVALID_HANDLE_VALUE, "Pin fixture directory");
        BY_HANDLE_FILE_INFORMATION info{};
        win(GetFileInformationByHandle(handle.value, &info), "Check pinned directory attributes");
        require((info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) &&
                !(info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT), "Expected a plain fixture directory");
        verify_handle(handle.value, path);
    }
};

void directory(const std::wstring& path) {
    const DirectoryPin check(path);
}

void make_directory(const std::wstring& path) {
    win(CreateDirectoryW(path.c_str(), nullptr), "Create exclusive fixture directory");
    directory(path);
}

DWORD checked_size(HANDLE handle, DWORD limit) {
    LARGE_INTEGER size{};
    win(GetFileSizeEx(handle, &size), "Read bounded fixture length");
    require(size.QuadPart >= 0 && size.QuadPart <= limit, "Unexpected fixture length");
    return static_cast<DWORD>(size.QuadPart);
}

std::string read_bytes(HANDLE handle, DWORD limit = 524288) {
    FILETIME creation{}, write{}, post_creation{}, post_write{};
    win(GetFileTime(handle, &creation, nullptr, &write), "Read fixture times");
    std::string bytes(checked_size(handle, limit), '\0');
    DWORD count = 0;
    win(ReadFile(handle, bytes.data(), static_cast<DWORD>(bytes.size()), &count, nullptr),
        "Read synthetic fixture");
    win(GetFileTime(handle, &post_creation, nullptr, &post_write), "Recheck fixture times");
    require(count == bytes.size() && checked_size(handle, limit) == count &&
            !CompareFileTime(&creation, &post_creation) && !CompareFileTime(&write, &post_write),
            "Fixture changed while reading");
    return bytes;
}

void create_payload(const std::wstring& path, const std::string& bytes) {
    Handle handle(CreateFileW(path.c_str(), GENERIC_WRITE | FILE_READ_ATTRIBUTES, 0, nullptr, CREATE_NEW,
                              FILE_ATTRIBUTE_NORMAL | read_flags, nullptr));
    win(handle.value != INVALID_HANDLE_VALUE, "Create exclusive synthetic file");
    verify_handle(handle.value, path);
    DWORD count = 0;
    win(WriteFile(handle.value, bytes.data(), static_cast<DWORD>(bytes.size()), &count, nullptr) &&
        count == bytes.size() && FlushFileBuffers(handle.value), "Write and flush synthetic file");
}

bool missing(const std::wstring& path) {
    if (GetFileAttributesW(path.c_str()) != INVALID_FILE_ATTRIBUTES) return false;
    win(GetLastError() == ERROR_FILE_NOT_FOUND, "Check for absent fixture name");
    return true;
}

void checkpoint() {
    std::cout << std::flush;
    require(std::cout.good(), "Could not flush probe evidence");
}

struct FileId128 { ULONGLONG serial; std::array<BYTE, 16> id; };

void measure(const char* test, const char* phase, const char* role, const std::wstring& path) {
    const auto attr = GetFileAttributesW(path.c_str());
    if (attr == INVALID_FILE_ATTRIBUTES && GetLastError() == ERROR_FILE_NOT_FOUND) {
        std::cout << "file\t" << test << '\t' << phase << '\t' << role << "\tabsent\n";
        return;
    }
    require(attr != INVALID_FILE_ATTRIBUTES && !(attr & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT)),
            "Expected a regular fixture file or explicit absence");
    Handle handle(CreateFileW(path.c_str(), GENERIC_READ, shared, nullptr, OPEN_EXISTING, read_flags, nullptr));
    win(handle.value != INVALID_HANDLE_VALUE, "Open fixture evidence");
    verify_handle(handle.value, path);
    BY_HANDLE_FILE_INFORMATION legacy{};
    FileId128 ext{};
    SetLastError(0);
    const BOOL legacy_ok = GetFileInformationByHandle(handle.value, &legacy);
    const DWORD legacy_error = legacy_ok ? 0 : GetLastError();
    SetLastError(0);
    const BOOL extended_ok = GetFileInformationByHandleEx(handle.value, static_cast<FILE_INFO_BY_HANDLE_CLASS>(18),
                                                          &ext, sizeof(ext));
    const DWORD extended_error = extended_ok ? 0 : GetLastError();
    if (legacy_ok)
        require(legacy.nNumberOfLinks <= 1 &&
                !(legacy.dwFileAttributes & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DIRECTORY)),
                "Unexpected links or file type");
    const auto bytes = read_bytes(handle.value);
    const auto index = (static_cast<ULONGLONG>(legacy.nFileIndexHigh) << 32) | legacy.nFileIndexLow;
    if (legacy_ok)
        require(((static_cast<ULONGLONG>(legacy.nFileSizeHigh) << 32) | legacy.nFileSizeLow) == bytes.size(),
                "Legacy and direct file sizes differ");
    std::cout << "file\t" << test << '\t' << phase << '\t' << role << "\tpresent\t" << bytes.size()
              << '\t' << sha256(bytes)
              << '\t' << legacy_ok << '\t' << legacy_error << '\t' << hex_number(legacy.dwVolumeSerialNumber, 4)
              << '\t' << hex_number(index, 8) << '\t' << extended_ok << '\t' << extended_error
              << '\t' << hex_number(ext.serial, 8) << '\t' << hex(ext.id.data(), ext.id.size()) << '\n';
}

struct Geometry {
    DWORD serial = 0, byte_sector = 0, sectors_cluster = 0, flags = 0;
    wchar_t label[256]{}, filesystem[32]{};
};

Geometry geometry(const std::wstring& volume) {
    Geometry result;
    DWORD max_name = 0, free = 0, total = 0;
    win(GetVolumeInformationW(volume.c_str(), result.label, std::size(result.label), &result.serial,
                              &max_name, &result.flags, result.filesystem, std::size(result.filesystem)),
        "Read fixture volume information");
    win(GetDiskFreeSpaceW(volume.c_str(), &result.sectors_cluster, &result.byte_sector, &free, &total),
        "Read fixture geometry");
    return result;
}

bool volume_guid(const std::wstring& path) {
    static const std::wregex pattern(
        LR"(^\\\\\?\\Volume\{[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}\}\\$)",
        std::regex::icase);
    return std::regex_match(path, pattern);
}

std::wstring bios(const wchar_t* name) {
    wchar_t value[256]{};
    DWORD bytes = sizeof(value);
    const LONG result = RegGetValueW(HKEY_LOCAL_MACHINE, L"HARDWARE\\DESCRIPTION\\System\\BIOS", name,
                                     RRF_RT_REG_SZ, nullptr, value, &bytes);
    require(result == ERROR_SUCCESS, "Guest firmware identity unavailable");
    return value;
}

void caller(bool standard_guest) {
    HANDLE token_handle = nullptr;
    win(OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token_handle), "Open current process token");
    Handle token(token_handle);
    TOKEN_ELEVATION elevation{};
    DWORD count = 0;
    win(GetTokenInformation(token.value, TokenElevation, &elevation, sizeof(elevation), &count),
        "Read current token elevation");
    require(!elevation.TokenIsElevated, "Do not run storage observations elevated");
    if (!standard_guest) return;
    require(bios(L"SystemManufacturer") == L"VMware, Inc." &&
            bios(L"SystemProductName") == L"VMware Virtual Platform", "Expected the provisioned VMware guest");
    GetTokenInformation(token.value, TokenGroups, nullptr, 0, &count);
    require(count && count <= 65536, "Unexpected group information length");
    std::vector<BYTE> groupsBuffer(count);
    win(GetTokenInformation(token.value, TokenGroups, groupsBuffer.data(), count, &count), "Read token groups");
    std::array<BYTE, SECURITY_MAX_SID_SIZE> builtin{};
    count = static_cast<DWORD>(builtin.size());
    win(CreateWellKnownSid(WinBuiltinAdministratorsSid, nullptr, builtin.data(), &count), "Create admin SID");
    const auto* groups = reinterpret_cast<const TOKEN_GROUPS*>(groupsBuffer.data());
    for (DWORD i = 0; i < groups->GroupCount; ++i) {
        require(!EqualSid(groups->Groups[i].Sid, builtin.data()), "Use a local standard account, not a filtered admin");
    }
}

struct Lab {
    std::wstring volume, parent, trial, nonce;
    bool guest = false;
    DWORD serial = 0;

    Geometry validate() const {
        const auto geo = geometry(volume);
        require(geo.serial && geo.serial == serial, "Unexpected fixture volume serial");
        if (guest) {
            require(GetDriveTypeW(volume.c_str()) == DRIVE_FIXED &&
                    std::wstring(geo.filesystem) == L"exFAT" && std::wstring(geo.label) == L"XAVCLAB" &&
                    static_cast<ULONGLONG>(geo.byte_sector) * geo.sectors_cluster == 131072,
                    "Expected the synthetic exFAT label and 128 KiB clusters");
            const auto path = volume + marker_name;
            const DWORD attr = attributes(path);
            require((attr & FILE_ATTRIBUTE_READONLY) && !(attr & FILE_ATTRIBUTE_DIRECTORY),
                    "Expected a readonly regular fixture marker");
            Handle marker(CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING,
                                      read_flags, nullptr));
            win(marker.value != INVALID_HANDLE_VALUE, "Open synthetic marker");
            verify_handle(marker.value, path);
            const std::string expected = "XAVC-SYNTHETIC-EXFAT-LAB/1\nnonce=" + utf8(nonce) +
                                         "\nserial=" + hex_number(serial, 4) + "\n";
            require(read_bytes(marker.value, 256) == expected, "Synthetic marker does not match independent input");
        } else {
            require(std::wstring(geo.filesystem) == L"NTFS", "Host control requires OS NTFS");
            directory(parent);
        }
        return geo;
    }
};

Lab host_lab() {
    wchar_t windows[MAX_PATH]{}, volume[128]{};
    const auto length = GetSystemWindowsDirectoryW(windows, std::size(windows));
    win(length && length < std::size(windows), "Resolve Windows location");
    const std::wstring os(windows);
    require(os.size() > 3 && os[1] == L':' && os[2] == L'\\', "Expected a local Windows directory");
    win(GetVolumeNameForVolumeMountPointW(os.substr(0, 3).c_str(), volume, std::size(volume)),
        "Resolve the OS volume");
    require(volume_guid(volume), "Invalid OS volume GUID");
    std::array<BYTE, 16> entropy{};
    require(BCryptGenRandom(nullptr, entropy.data(), static_cast<ULONG>(entropy.size()),
                            BCRYPT_USE_SYSTEM_PREFERRED_RNG) >= 0, "Generate an exclusive test nonce");
    const auto nonce = wide(hex(entropy.data(), entropy.size()));
    const auto parent = volume + os.substr(3) + L"\\Temp";
    return {volume, parent, parent + L"\\XAVC-Probe-" + nonce, nonce, false, geometry(volume).serial};
}

Lab guest_lab(const std::wstring& volume, const std::wstring& serial, const std::wstring& nonce) {
    require(volume_guid(volume) && std::regex_match(serial, std::wregex(L"[0-9a-f]{8}")) &&
            std::regex_match(nonce, std::wregex(L"[0-9a-f]{32}")), "Invalid fixture GUID, serial or nonce");
    return {volume, {}, volume + L"XAVC-Probe-" + nonce, nonce, true,
            static_cast<DWORD>(std::stoul(serial, nullptr, 16))};
}

enum class Control { plain, deny_target, hold_target, hold_stage, occupied_backup };

void list_fixture(const char* test, const char* phase, const char* label, const std::wstring& dir) {
    WIN32_FIND_DATAW found{};
    const auto wildcard = dir + L"\\*";
    const HANDLE search = FindFirstFileW(wildcard.c_str(), &found);
    if (search == INVALID_HANDLE_VALUE) {
        require(GetLastError() == ERROR_FILE_NOT_FOUND, "Fixture directory listing failed");
        std::cout << "directory\t" << test << '\t' << phase << '\t' << label << "\t(empty)\n";
        return;
    }
    std::vector<std::wstring> names;
    try {
        do {
            std::wstring name = found.cFileName;
            if (name == L"." || name == L"..") continue;
            require(names.size() < 32 && name.find_first_of(L"\t\r\n") == std::wstring::npos,
                    "Unexpected fixture directory entries");
            names.push_back(name);
        } while (FindNextFileW(search, &found));
        require(GetLastError() == ERROR_NO_MORE_FILES, "Incomplete fixture directory listing");
    } catch (...) {
        FindClose(search);
        throw;
    }
    win(FindClose(search), "Close fixture directory enumeration");
    std::sort(names.begin(), names.end());
    std::cout << "directory\t" << test << '\t' << phase << '\t' << label;
    for (const auto& name : names) std::cout << '\t' << utf8(name);
    std::cout << '\n';
}

struct Case {
    const char* name;
    std::wstring root, incoming, saved;
    Control control;
    bool multi = false;

    void evidence(const char* phase) const {
        const DirectoryPin root_pin(root), stage_pin(incoming), backup_pin(saved);
        measure(name, phase, "target", root + L"\\target.bin");
        measure(name, phase, "stage", incoming + L"\\stage.bin");
        measure(name, phase, "backup", saved + L"\\backup.bin");
        list_fixture(name, phase, "root", root);
        if (incoming != root) list_fixture(name, phase, "incoming", incoming);
        if (saved != root) list_fixture(name, phase, "saved", saved);
    }

    void run(const Lab& lab) const {
        lab.validate();
        directory(lab.trial);
        make_directory(root);
        if (incoming != root) make_directory(incoming);
        if (saved != root) make_directory(saved);
        const DirectoryPin root_pin(root), stage_pin(incoming), backup_pin(saved);
        const auto target = root + L"\\target.bin";
        const auto stage = incoming + L"\\stage.bin";
        const auto backup = saved + L"\\backup.bin";
        create_payload(target, multi ? std::string(2 * 131072 + 3, 'o') : old_data);
        create_payload(stage, multi ? std::string(2 * 131072 + 7, 'i') : new_data);
        if (control == Control::occupied_backup) create_payload(backup, "occupied synthetic backup\n");
        evidence("before");
        checkpoint();
        lab.validate();
        if (!missing(backup)) {
            require(control == Control::occupied_backup, "Unexpected occupied backup");
            std::cout << "replace_skipped\t" << name << "\tbackup_exists\n";
            evidence("after");
            return;
        }
        require(control != Control::occupied_backup, "Occupied-backup control disappeared");
        BOOL ok;
        DWORD error;
        {
            const bool holding = control != Control::plain;
            const auto& held = control == Control::hold_stage ? stage : target;
            const DWORD sharing = control == Control::deny_target ? FILE_SHARE_READ | FILE_SHARE_WRITE : shared;
            Handle hold(holding ? CreateFileW(held.c_str(), GENERIC_READ, sharing,
                                               nullptr, OPEN_EXISTING, read_flags, nullptr) : nullptr);
            if (holding) {
                win(hold.value != INVALID_HANDLE_VALUE, "Open negative-control handle");
                verify_handle(hold.value, held);
            }
            SetLastError(0);
            ok = ReplaceFileW(target.c_str(), stage.c_str(), backup.c_str(), 0, nullptr, nullptr);
            error = ok ? 0 : GetLastError();
        }
        std::cout << "replace\t" << name << '\t' << ok << '\t' << error << '\n' << std::flush;
        lab.validate();
        evidence("after");
    }
};

void experiment(const Lab& lab, bool reopen) {
    const Geometry geo = lab.validate();
    require(reopen || !(geo.flags & FILE_READ_ONLY_VOLUME), "Synthetic run requires a writable fixture volume");
    std::cout << "scope\t" << (lab.guest ? "guest-exfat" : "host-ntfs") << '\t'
              << (reopen ? "reopen-only" : "single-run") << '\t' << utf8(lab.trial) << '\t'
              << hex_number(geo.serial, 4) << '\t' << geo.byte_sector << '\t' << geo.sectors_cluster
              << '\t' << hex_number(geo.flags, 4) << '\n';
    checkpoint();
    if (lab.guest) {
        if (!reopen) make_directory(lab.trial);
    } else {
        const DirectoryPin parent_pin(lab.parent);
        make_directory(lab.trial);
    }
    const DirectoryPin trial_pin(lab.trial);
    const std::wstring same = lab.trial + L"\\same", cross = lab.trial + L"\\cross",
                       denied = lab.trial + L"\\denied", held_target = lab.trial + L"\\held_target",
                       held_stage = lab.trial + L"\\held_stage", occupied = lab.trial + L"\\occupied";
    for (const auto& item : std::array{
             Case{"same", same, same, same, Control::plain},
             Case{"cross", cross, cross + L"\\incoming", cross + L"\\saved", Control::plain, true},
             Case{"denied", denied, denied + L"\\incoming", denied + L"\\saved", Control::deny_target},
             Case{"held_target", held_target, held_target, held_target, Control::hold_target},
             Case{"held_stage", held_stage, held_stage, held_stage, Control::hold_stage},
             Case{"occupied", occupied, occupied, occupied, Control::occupied_backup}}) {
        if (reopen) item.evidence("reopened");
        else item.run(lab);
    }
    const auto reuse = lab.trial + L"\\reuse";
    const auto target = reuse + L"\\target.bin", former = reuse + L"\\former.bin";
    lab.validate();
    if (!reopen) make_directory(reuse);
    const DirectoryPin reuse_pin(reuse);
    if (!reopen) {
        create_payload(target, old_data);
        measure("reuse", "before", "target", target);
        checkpoint();
        require(missing(former), "Unexpected occupied former name");
        lab.validate();
        win(MoveFileExW(target.c_str(), former.c_str(), 0), "Move synthetic file to its exclusive former name");
        create_payload(target, old_data);
    }
    measure("reuse", reopen ? "reopened" : "after", "target", target);
    measure("reuse", reopen ? "reopened" : "after", "former", former);
    lab.validate();
}
}

int wmain(int argc, wchar_t** argv) {
    std::cout << "format\txavc-synthetic-storage-probe-v2\n";
    try {
        const std::wstring mode = argc > 1 ? argv[1] : L"";
        if (argc == 2 && mode == L"--host-ntfs-control") {
            caller(false);
            experiment(host_lab(), false);
        } else if (argc == 5 && (mode == L"--guest-run" || mode == L"--guest-reopen")) {
            caller(true);
            experiment(guest_lab(argv[2], argv[3], argv[4]), mode == L"--guest-reopen");
        } else {
            throw std::runtime_error("Expected explicit host control, or guest mode with volume GUID, serial and nonce");
        }
        std::cout << "observation_complete\t1\nwrite_authorized\t0\n";
        return std::cout.good() ? 0 : 2;
    } catch (const std::exception& error) {
        std::cout << "failure\t" << error.what() << "\nobservation_complete\t0\nwrite_authorized\t0\n";
        return 1;
    }
}
