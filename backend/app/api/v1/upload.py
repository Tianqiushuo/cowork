from fastapi import APIRouter, UploadFile, File, HTTPException
import httpx
from datetime import datetime

router = APIRouter(prefix="/upload", tags=["upload"])

UPLOAD_CONFIG = {
    "upload_url": "http://itgw.sangfor.com/platform/minio/oss/upload",
    "bucket_name": "sundray-portal",
    "folder_name": "clue",
    "base_url": "https://prm.epass.sundray.com/static",
    "ip_url": "itminio.sangfor.com",
}


@router.post("/image")
async def upload_image(file: UploadFile = File(...)):
    """上传图片到OSS"""
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="只能上传图片文件")

    file_name = f"{file.filename.rsplit('.', 1)[0]}_{datetime.now().strftime('%Y%m%d%H%M%S')}.{file.filename.rsplit('.', 1)[-1]}"
    folder_path = f"{UPLOAD_CONFIG['folder_name']}/{datetime.now().strftime('%Y%m%d')}/"

    content = await file.read()
    files = {"file": (file_name, content, file.content_type)}
    data = {
        "bucketName": UPLOAD_CONFIG["bucket_name"],
        "folderName": folder_path,
        "fileName": file_name,
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(UPLOAD_CONFIG["upload_url"], files=files, data=data)

    if response.status_code != 200:
        raise HTTPException(status_code=500, detail="上传失败")

    result = response.json()
    file_url = result.get("url", "")

    if file_url and UPLOAD_CONFIG["ip_url"] in file_url:
        start = file_url.find(UPLOAD_CONFIG["ip_url"]) + len(UPLOAD_CONFIG["ip_url"])
        relative = file_url[start:]
        url = UPLOAD_CONFIG["base_url"] + relative
    else:
        url = file_url

    return {"url": url}
