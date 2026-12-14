#!/usr/bin/env python3
"""准备 NLP 判题镜像所需的离线 NLTK 语料压缩包。

用法示例：
  # 1. 下载 4 个常用语料到 deploy/nlp-judge-nltk/（本地直接构建镜像）
  python deploy/prepare-nlp-nltk-data.py

  # 2. 下载并打包成单个归档文件，便于上传到国内云服务器离线构建
  python deploy/prepare-nlp-nltk-data.py --archive tmp/nltk_data.tar.gz

  # 3. 在服务器端从已上传的归档解包到 deploy/nlp-judge-nltk/
  python deploy/prepare-nlp-nltk-data.py --from-archive /tmp/nltk_data.tar.gz
"""

from __future__ import annotations

import argparse
import io
import os
import tarfile
import urllib.request
import zipfile
from pathlib import Path

DEFAULT_BASE_URLS = (
    'https://cdn.jsdelivr.net/gh/nltk/nltk_data@gh-pages/packages',
    'https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages',
)

PACKAGES = (
    ('tokenizers', 'punkt_tab'),
    ('corpora', 'stopwords'),
    ('corpora', 'wordnet'),
    ('taggers', 'averaged_perceptron_tagger_eng'),
)


def is_valid_zip(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size == 0:
        return False
    try:
        with zipfile.ZipFile(path, 'r') as zf:
            return zf.testzip() is None
    except zipfile.BadZipFile:
        return False


def download_package(cat: str, name: str, dst: Path, base_urls: tuple[str, ...], timeout: int) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None
    for base in base_urls:
        url = f"{base.rstrip('/')}/{cat}/{name}.zip"
        try:
            print(f'Downloading {cat}/{name} from {url} ...', flush=True)
            req = urllib.request.Request(url, headers={'User-Agent': 'companion-nlp-judge/1.0'})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read()
            with zipfile.ZipFile(io.BytesIO(data), 'r') as zf:
                bad = zf.testzip()
                if bad is not None:
                    raise zipfile.BadZipFile(f'Corrupted entry in zip: {bad}')
            tmp_path = dst.with_suffix('.zip.tmp')
            tmp_path.write_bytes(data)
            os.replace(tmp_path, dst)
            print(f'  saved {dst} ({len(data):,} bytes)', flush=True)
            return
        except Exception as exc:
            print(f'  failed {url}: {exc}', flush=True)
            last_error = exc
    raise RuntimeError(f'Unable to download {cat}/{name}: {last_error}') from last_error


def unpack_archive(archive_path: Path, target_dir: Path) -> None:
    expected = {f'{cat}/{name}.zip' for cat, name in PACKAGES}
    with tarfile.open(archive_path, 'r:*') as tf:
        for member in tf.getmembers():
            rel = member.name.lstrip('./')
            if rel not in expected:
                continue
            dst = target_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            extracted = tf.extractfile(member)
            if extracted is None:
                continue
            data = extracted.read()
            with zipfile.ZipFile(io.BytesIO(data), 'r') as zf:
                if zf.testzip() is not None:
                    raise RuntimeError(f'Corrupted zip in archive: {rel}')
            dst.write_bytes(data)
            print(f'Extracted {rel} -> {dst} ({len(data):,} bytes)', flush=True)
    missing = [f'{c}/{n}.zip' for c, n in PACKAGES if not is_valid_zip(target_dir / c / f'{n}.zip')]
    if missing:
        raise RuntimeError(f'Archive missing required NLTK packages: {", ".join(missing)}')


def create_archive(source_dir: Path, archive_path: Path) -> None:
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive_path, 'w:gz') as tf:
        for cat, name in PACKAGES:
            rel = f'{cat}/{name}.zip'
            full = source_dir / rel
            if not is_valid_zip(full):
                raise RuntimeError(f'Missing or invalid NLTK zip: {full}')
            tf.add(full, arcname=rel)
    print(f'Archived NLTK data -> {archive_path} ({archive_path.stat().st_size:,} bytes)', flush=True)


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description='准备 NLP 判题镜像所需的离线 NLTK 语料')
    parser.add_argument(
        '--output-dir',
        type=Path,
        default=repo_root / 'deploy' / 'nlp-judge-nltk',
        help='存放语料 zip 的目标目录（默认：deploy/nlp-judge-nltk）',
    )
    parser.add_argument(
        '--base-url',
        action='append',
        dest='base_urls',
        help='自定义 NLTK packages 镜像根地址，可多次指定',
    )
    parser.add_argument('--timeout', type=int, default=45, help='单个文件下载超时秒数（默认 45）')
    parser.add_argument('--force', action='store_true', help='忽略本地已有文件并重新下载')
    parser.add_argument('--archive', type=Path, help='额外打包为一个 .tar.gz 归档文件')
    parser.add_argument('--from-archive', type=Path, help='从离线 .tar.gz 归档解包，不访问网络')
    args = parser.parse_args()

    if args.from_archive:
        unpack_archive(args.from_archive, args.output_dir)
        return 0

    base_urls = tuple(args.base_urls) if args.base_urls else DEFAULT_BASE_URLS
    for cat, name in PACKAGES:
        dst = args.output_dir / cat / f'{name}.zip'
        if not args.force and is_valid_zip(dst):
            print(f'Using cached {dst} ({dst.stat().st_size:,} bytes)', flush=True)
            continue
        download_package(cat, name, dst, base_urls, args.timeout)

    if args.archive:
        create_archive(args.output_dir, args.archive)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
