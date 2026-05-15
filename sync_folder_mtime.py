# sync_folder_mtime.py
# Windows 11 可用
# 功能：递归修改文件夹修改时间，使其等于内部所有文件的最新修改时间
# python sync_folder_mtime.py "C:\Users\zzj403\Downloads"  --apply


from pathlib import Path
import os
import argparse
from datetime import datetime


def format_time(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def sync_folder_mtime(folder: Path, apply: bool = False) -> float | None:
    """
    递归同步 folder 的修改时间。
    返回该 folder 内部所有文件中的最新 mtime。
    如果该 folder 及其子文件夹内没有任何文件，则返回 None。
    """
    newest_mtime = None

    try:
        entries = list(folder.iterdir())
    except PermissionError:
        print(f"[跳过] 无权限访问: {folder}")
        return None

    for entry in entries:
        # 避免符号链接造成循环
        if entry.is_symlink():
            continue

        if entry.is_file():
            try:
                mtime = entry.stat().st_mtime
                if newest_mtime is None or mtime > newest_mtime:
                    newest_mtime = mtime
            except PermissionError:
                print(f"[跳过] 无权限读取文件: {entry}")

        elif entry.is_dir():
            child_newest = sync_folder_mtime(entry, apply=apply)

            # 子文件夹中存在文件时，把子文件夹的最新文件时间纳入父文件夹统计
            if child_newest is not None:
                if newest_mtime is None or child_newest > newest_mtime:
                    newest_mtime = child_newest

    # 如果当前文件夹内部存在文件，则修改当前文件夹的修改时间
    if newest_mtime is not None:
        old_mtime = folder.stat().st_mtime

        print(
            f"[{'修改' if apply else '预览'}] {folder}\n"
            f"    原时间: {format_time(old_mtime)}\n"
            f"    新时间: {format_time(newest_mtime)}"
        )

        if apply:
            # 保留原访问时间 atime，只修改 mtime
            old_atime = folder.stat().st_atime
            os.utime(folder, (old_atime, newest_mtime))

    return newest_mtime


def main():
    parser = argparse.ArgumentParser(
        description="递归修改文件夹修改日期为其内部所有文件的最新修改日期"
    )
    parser.add_argument(
        "root",
        help="需要处理的根目录路径，例如 D:\\data\\images"
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="真正执行修改；不加该参数时只预览"
    )

    args = parser.parse_args()
    root = Path(args.root).resolve()

    if not root.exists():
        raise FileNotFoundError(f"路径不存在: {root}")

    if not root.is_dir():
        raise NotADirectoryError(f"不是文件夹: {root}")

    sync_folder_mtime(root, apply=args.apply)

    if not args.apply:
        print("\n当前为预览模式，没有真正修改。确认无误后请加 --apply 执行。")


if __name__ == "__main__":
    main()