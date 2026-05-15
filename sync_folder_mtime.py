# sync_folder_mtime.py
# Windows 11 可用
#
# 功能：
# 1. 递归修改文件夹修改时间，使其等于内部所有文件的最新修改时间
# 2. 可选：同时修改文件夹创建时间
#
# 示例：
# 预览修改时间：
# python sync_folder_mtime.py "D:\mu_folder"
#
# 真正修改修改时间：
# python sync_folder_mtime.py "D:\mu_folder" --apply
#
# 预览修改时间 + 创建时间：
# python sync_folder_mtime.py "D:\mu_folder" --ctime
#
# 真正修改时间 + 创建时间：
# python sync_folder_mtime.py "D:\mu_folder" --ctime --apply
#
# 只修改创建时间：
# python sync_folder_mtime.py "D:\mu_folder" --ctime --no-mtime --apply

from pathlib import Path
import os
import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime


WINDOWS_EPOCH_OFFSET = 116444736000000000
HUNDREDS_OF_NANOSECONDS = 10_000_000


def format_time(ts: float | None) -> str:
    if ts is None:
        return "None"
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def get_folder_ctime(path: Path) -> float:
    """
    Windows 下 st_ctime 表示创建时间。
    注意：Linux/macOS 下 st_ctime 通常不是创建时间，而是元数据变更时间。
    """
    return path.stat().st_ctime


def unix_time_to_filetime(timestamp: float) -> wintypes.FILETIME:
    """
    将 Unix timestamp 转为 Windows FILETIME。
    FILETIME 是从 1601-01-01 开始的 100ns 间隔数。
    """
    filetime = int(timestamp * HUNDREDS_OF_NANOSECONDS) + WINDOWS_EPOCH_OFFSET
    return wintypes.FILETIME(
        filetime & 0xFFFFFFFF,
        filetime >> 32,
    )


def to_windows_long_path(path: Path) -> str:
    """
    转换为 Windows 长路径格式，降低长路径报错概率。
    """
    path_str = str(path.resolve())

    if not os.name == "nt":
        return path_str

    if path_str.startswith("\\\\?\\"):
        return path_str

    if path_str.startswith("\\\\"):
        return "\\\\?\\UNC\\" + path_str[2:]

    return "\\\\?\\" + path_str


def set_windows_folder_times(
    folder: Path,
    *,
    ctime: float | None = None,
    atime: float | None = None,
    mtime: float | None = None,
) -> None:
    """
    使用 Windows API 修改文件夹时间。

    ctime: 创建时间
    atime: 访问时间
    mtime: 修改时间

    传入 None 表示不修改对应字段。
    """

    if os.name != "nt":
        raise RuntimeError("修改创建时间仅支持 Windows 系统。")

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    FILE_WRITE_ATTRIBUTES = 0x0100
    FILE_SHARE_READ = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    FILE_SHARE_DELETE = 0x00000004
    OPEN_EXISTING = 3
    FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    kernel32.CreateFileW.restype = wintypes.HANDLE

    kernel32.SetFileTime.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
    ]
    kernel32.SetFileTime.restype = wintypes.BOOL

    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    handle = kernel32.CreateFileW(
        to_windows_long_path(folder),
        FILE_WRITE_ATTRIBUTES,
        FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
        None,
        OPEN_EXISTING,
        FILE_FLAG_BACKUP_SEMANTICS,
        None,
    )

    if handle == INVALID_HANDLE_VALUE:
        raise ctypes.WinError(ctypes.get_last_error())

    try:
        ctime_ft = unix_time_to_filetime(ctime) if ctime is not None else None
        atime_ft = unix_time_to_filetime(atime) if atime is not None else None
        mtime_ft = unix_time_to_filetime(mtime) if mtime is not None else None

        ok = kernel32.SetFileTime(
            handle,
            ctypes.byref(ctime_ft) if ctime_ft is not None else None,
            ctypes.byref(atime_ft) if atime_ft is not None else None,
            ctypes.byref(mtime_ft) if mtime_ft is not None else None,
        )

        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())

    finally:
        kernel32.CloseHandle(handle)


def sync_folder_time(
    folder: Path,
    *,
    apply: bool = False,
    sync_mtime: bool = True,
    sync_ctime: bool = False,
) -> float | None:
    """
    递归同步 folder 的时间。

    返回：
        当前 folder 及其子文件夹内部所有文件中的最新 mtime。

    说明：
        如果当前 folder 及其所有子文件夹内没有任何文件，则返回 None。
    """

    newest_mtime: float | None = None

    try:
        entries = list(folder.iterdir())
    except PermissionError:
        print(f"[跳过] 无权限访问文件夹: {folder}")
        return None
    except OSError as e:
        print(f"[跳过] 无法访问文件夹: {folder}")
        print(f"    原因: {e}")
        return None

    for entry in entries:
        if entry.is_symlink():
            continue

        if entry.is_file():
            try:
                mtime = entry.stat().st_mtime
                if newest_mtime is None or mtime > newest_mtime:
                    newest_mtime = mtime
            except PermissionError:
                print(f"[跳过] 无权限读取文件: {entry}")
            except OSError as e:
                print(f"[跳过] 无法读取文件: {entry}")
                print(f"    原因: {e}")

        elif entry.is_dir():
            child_newest = sync_folder_time(
                entry,
                apply=apply,
                sync_mtime=sync_mtime,
                sync_ctime=sync_ctime,
            )

            if child_newest is not None:
                if newest_mtime is None or child_newest > newest_mtime:
                    newest_mtime = child_newest

    if newest_mtime is None:
        return None

    try:
        stat_info = folder.stat()
        old_atime = stat_info.st_atime
        old_mtime = stat_info.st_mtime
        old_ctime = get_folder_ctime(folder)
    except PermissionError:
        print(f"[跳过] 无权限读取文件夹时间: {folder}")
        return newest_mtime
    except OSError as e:
        print(f"[跳过] 无法读取文件夹时间: {folder}")
        print(f"    原因: {e}")
        return newest_mtime

    action = "修改" if apply else "预览"

    print(f"[{action}] {folder}")

    if sync_mtime:
        print(f"    原修改时间: {format_time(old_mtime)}")
        print(f"    新修改时间: {format_time(newest_mtime)}")

    if sync_ctime:
        print(f"    原创建时间: {format_time(old_ctime)}")
        print(f"    新创建时间: {format_time(newest_mtime)}")

    if apply:
        try:
            if sync_ctime:
                set_windows_folder_times(
                    folder,
                    ctime=newest_mtime if sync_ctime else None,
                    atime=old_atime,
                    mtime=newest_mtime if sync_mtime else None,
                )
            elif sync_mtime:
                os.utime(folder, (old_atime, newest_mtime))

        except PermissionError:
            print(f"[失败] 无权限修改文件夹时间: {folder}")
        except OSError as e:
            print(f"[失败] 修改文件夹时间失败: {folder}")
            print(f"    原因: {e}")

    return newest_mtime


def main() -> None:
    parser = argparse.ArgumentParser(
        description="递归修改文件夹时间，使其等于内部所有文件的最新修改时间"
    )

    parser.add_argument(
        "root",
        help=r"需要处理的根目录路径，例如 D:\data\images",
    )

    parser.add_argument(
        "--apply",
        action="store_true",
        help="真正执行修改；不加该参数时只预览",
    )

    parser.add_argument(
        "--ctime",
        action="store_true",
        help="同时修改文件夹创建时间。Windows 专用。",
    )

    parser.add_argument(
        "--no-mtime",
        action="store_true",
        help="不修改文件夹修改时间。可配合 --ctime 实现只修改创建时间。",
    )

    args = parser.parse_args()

    root = Path(args.root).resolve()

    if not root.exists():
        raise FileNotFoundError(f"路径不存在: {root}")

    if not root.is_dir():
        raise NotADirectoryError(f"不是文件夹: {root}")

    sync_mtime = not args.no_mtime
    sync_ctime = args.ctime

    if not sync_mtime and not sync_ctime:
        raise ValueError("未选择任何需要同步的时间字段。请启用修改时间或使用 --ctime。")

    if sync_ctime and os.name != "nt":
        raise RuntimeError("修改文件夹创建时间仅支持 Windows 系统。")

    sync_folder_time(
        root,
        apply=args.apply,
        sync_mtime=sync_mtime,
        sync_ctime=sync_ctime,
    )

    if not args.apply:
        print("\n当前为预览模式，没有真正修改。确认无误后请加 --apply 执行。")


if __name__ == "__main__":
    main()