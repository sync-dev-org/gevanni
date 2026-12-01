"""HTTP artifact responses retain the storage lease through sending and cleanup."""

from starlette.responses import FileResponse, Response

from gevanni.server.artifacts import artifact_path


class ArtifactResponse(Response):
    """The path lease covers headers, body, ranges, disconnects and send errors."""

    def __init__(self, store, artifact, *, filename):
        super().__init__()
        self.store, self.artifact, self.filename = store, artifact, filename

    async def __call__(self, scope, receive, send):
        with artifact_path(self.store, self.artifact) as path:
            response = FileResponse(
                path,
                media_type=self.artifact["mime_type"] or "application/octet-stream",
                filename=self.filename,
                content_disposition_type="inline",
            )
            await response(scope, receive, send)
