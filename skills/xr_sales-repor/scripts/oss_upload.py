# -*- coding: utf-8 -*-
"""
OSS 文件上传工具
上传文件到 MinIO OSS 并返回公网访问 URL
"""
import os
import sys
from datetime import datetime
import requests

try:
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except (AttributeError, OSError):
    pass

UPLOAD_URL = "http://itgw.sangfor.com/platform/minio/oss/upload"
BUCKET_NAME = "sundray-portal"
PUBLIC_BASE_URL = "https://prm.epass.sundray.com/static"
INTERNAL_HOST = "itminio.sangfor.com"


def build_public_url(file_url: str) -> str:
    """将内部 MinIO URL 转换为公网可访问的 URL"""
    if file_url and INTERNAL_HOST in file_url:
        idx = file_url.find(INTERNAL_HOST) + len(INTERNAL_HOST)
        return PUBLIC_BASE_URL + file_url[idx:]
    return file_url


def upload_one(file_path: str, folder_root: str = "sales-report", cover: bool = False) -> dict:
    """
    上传单个文件到 OSS

    Args:
        file_path: 本地文件路径
        folder_root: OSS 目录前缀，默认 "sales-report"
        cover: 是否覆盖同名文件，False 则自动加时间戳后缀

    Returns:
        dict: {fileUrl, url, fileName, ossFileName, folderName, raw}
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(file_path)

    original = os.path.basename(file_path)
    if cover:
        oss_name = original
    else:
        base, ext = os.path.splitext(original)
        oss_name = f"{base}_{datetime.now().strftime('%Y%m%d%H%M%S')}{ext}"

    folder_name = f"{folder_root}/{datetime.now().strftime('%Y%m%d')}/"

    with open(file_path, "rb") as f:
        files = {"file": (oss_name, f, "application/octet-stream")}
        data = {
            "bucketName": BUCKET_NAME,
            "folderName": folder_name,
            "fileName": oss_name,
        }
        r = requests.post(UPLOAD_URL, files=files, data=data, timeout=120)

    r.raise_for_status()
    payload = r.json()
    file_url = payload.get("url", "")
    return {
        "fileUrl": file_url,
        "url": build_public_url(file_url),
        "fileName": original,
        "ossFileName": oss_name,
        "folderName": folder_name,
        "raw": payload,
    }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python oss_upload.py <文件路径>")
        sys.exit(1)
    result = upload_one(sys.argv[1])
    print(f"公网URL: {result['url']}")
