"""Read-only MCP tools over stdio for the synthetic ETL platform."""

import json
import os
from pathlib import Path
from typing import Generic, Literal, TypeVar

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel

from playbook.models import Attempt, JobId, JobStatus


T = TypeVar("T")


class LookupResult(BaseModel, Generic[T]):
    outcome: Literal["ok", "not_found", "temporarily_unavailable"]
    data: T | None = None


server = FastMCP("synthetic-etl")
read_only = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
fixture_file = Path(os.environ.get(
    "PLAYBOOK_MCP_JOB_FIXTURES", Path(__file__).parent / "data" / "jobs.json",
))
jobs = json.loads(fixture_file.read_text(encoding="utf-8"))


def lookup(job_id: int, field: str) -> dict:
    job = jobs.get(str(job_id))
    if job is None:
        return {"outcome": "not_found"}
    if job.get("unavailable_tool") == field:
        return {"outcome": "temporarily_unavailable"}
    return {"outcome": "ok", "data": job[field]}


@server.tool(annotations=read_only)
def get_job_status(job_id: JobId) -> LookupResult[JobStatus]:
    """Return status and resource limits for a synthetic job."""
    return LookupResult[JobStatus].model_validate(lookup(job_id, "status"))


@server.tool(annotations=read_only)
def get_job_attempts(job_id: JobId) -> LookupResult[list[Attempt]]:
    """Return attempt summaries for a synthetic job."""
    return LookupResult[list[Attempt]].model_validate(lookup(job_id, "attempts"))


if __name__ == "__main__":
    server.run(transport="stdio")
