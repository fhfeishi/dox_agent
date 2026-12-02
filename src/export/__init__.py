"""One door for everything that leaves the server as a file.

Every export is a watermarked PDF rendered on the server; the browser never receives an editable
original (design §6). Callers describe *what* to export (``ExportJob``) and this package decides
*how*: which renderer, which filename, which audit event, which watermark.
"""

from .job import ExportJob, ExportResult, Kind, build, build_async
from .naming import content_disposition

__all__ = ["ExportJob", "ExportResult", "Kind", "build", "build_async", "content_disposition"]
