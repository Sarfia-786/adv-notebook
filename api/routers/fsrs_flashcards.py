"""FastAPI router for R41-F60 (Spaced-Repetition Flashcards & R42 DeepTutor Escalation)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.fsrs_flashcards.fsrs_flashcards_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    FEATURE_ID,
    FlashcardCreateRequest,
    FlashcardListResponse,
    FlashcardRunResponse,
    FlashcardUpdateRequest,
    FsrsReviewRequest,
    FsrsReviewResponse,
)
from research.fsrs_flashcards.fsrs_flashcards_service import (
    get_fsrs_flashcards_service,
)

router = APIRouter(tags=["R41-F60 Spaced-Repetition Flashcards"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=FlashcardRunResponse, status_code=201)
    async def create_flashcard_deck(
        payload: FlashcardCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> FlashcardRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_fsrs_flashcards_service().create_deck(
                tenant_id=auth.tenant_id,
                idempotency_key=idempotency_key,
                request=payload,
            )
            response.status_code = 200 if replayed else 201
            return result
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    f"{FEATURE_ID}.create_flashcard_deck", exc
                ),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def fsrs_flashcards_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            service = get_fsrs_flashcards_service()
            return await service.repository.probe_healthz(auth.tenant_id)
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    f"{FEATURE_ID}.fsrs_flashcards_healthz", exc
                ),
            ) from exc

    @router.get(prefix, response_model=FlashcardListResponse)
    async def list_flashcard_decks(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> FlashcardListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_fsrs_flashcards_service().list_decks(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    f"{FEATURE_ID}.list_flashcard_decks", exc
                ),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=FlashcardRunResponse)
    async def get_flashcard_deck(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> FlashcardRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_fsrs_flashcards_service().get_deck(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(f"{FEATURE_ID}.get_flashcard_deck", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=FlashcardRunResponse)
    async def update_flashcard_deck(
        run_id: str,
        payload: FlashcardUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> FlashcardRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_fsrs_flashcards_service().update_deck(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    f"{FEATURE_ID}.update_flashcard_deck", exc
                ),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_flashcard_deck(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_fsrs_flashcards_service().delete_deck(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    f"{FEATURE_ID}.delete_flashcard_deck", exc
                ),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/review", response_model=FsrsReviewResponse)
    async def review_flashcard(
        run_id: str,
        payload: FsrsReviewRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> FsrsReviewResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_fsrs_flashcards_service().review_card(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(f"{FEATURE_ID}.review_flashcard", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_flashcard_deck(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_fsrs_flashcards_service().get_deck(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_fsrs_flashcards_service().stream_events(
                    tenant_id=auth.tenant_id, run_id=run_id
                ),
                media_type="text/event-stream",
                headers=dict(NO_STORE_HEADERS),
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    f"{FEATURE_ID}.stream_flashcard_deck", exc
                ),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
