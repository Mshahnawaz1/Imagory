"""File types recognized by the offline library."""

# Keep the existing Takeout cleanup photo classification. Cleanup still copies and dates
# every other original, including videos and WebP, even when the gallery can preview it.
CLEANUP_IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".gif", ".heic", ".heif"})
VIDEO_EXTENSIONS = frozenset(
    {
        ".3g2",
        ".3gp",
        ".asf",
        ".avi",
        ".divx",
        ".h264",
        ".h265",
        ".hevc",
        ".m2t",
        ".m2ts",
        ".m2v",
        ".m4v",
        ".mkv",
        ".mmv",
        ".mod",
        ".mov",
        ".mp4",
        ".mpe",
        ".mpeg",
        ".mpg",
        ".mts",
        ".ogv",
        ".tod",
        ".ts",
        ".vob",
        ".webm",
        ".wmv",
    }
)
GALLERY_EXTENSIONS = CLEANUP_IMAGE_EXTENSIONS | VIDEO_EXTENSIONS | {".webp"}
VIDEO_FORMAT = "VIDEO"
