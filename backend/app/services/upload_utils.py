from pathlib import Path
from fastapi import HTTPException, UploadFile, status


def validate_upload_bytes(
    upload_file: UploadFile,
    *,
    allowed_extensions: tuple[str, ...],
    max_size_mb: int,
    file_label: str = "file",
    invalid_type_detail: str | None = None,
) -> tuple[str, bytes]:
    """Validate uploaded filename extension, non-empty payload, and byte size limit."""
    original_name = Path(upload_file.filename or "").name
    exts = tuple(ext.lower() for ext in allowed_extensions)
    if not any(original_name.lower().endswith(ext) for ext in exts):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=invalid_type_detail or f"Only {', '.join(exts)} files are supported.",
        )

    content = upload_file.file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Uploaded {file_label} is empty.",
        )

    max_bytes = max_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"{file_label.capitalize()} exceeds maximum allowed size of {max_size_mb} MB.",
        )

    return original_name, content
