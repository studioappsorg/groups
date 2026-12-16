"""Errors as RFC 9457 problem details (studioapps.common.problems), or as a page in the community."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import Response
from studioapps.common.problems import ProblemError, Problems, not_found

__all__ = ["ProblemError", "install", "not_found", "problems"]

problems = Problems("https://getstudioapps.com/problems/groups/", logging.getLogger("groups"))


def _page(request: Request, exc: ProblemError) -> Response | None:
    if getattr(request.state, "portal", None) is None:
        return None
    from .portal import error_page

    return error_page(request, exc.status, exc.title, exc.detail or "")


def install(app: FastAPI) -> None:
    problems.install(app, _page)
