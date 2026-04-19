from __future__ import annotations

from app.core.config import get_settings
from app.core.database import get_session
from app.models.models import Asset
from app.services.crawler.multi_source_crawler import crawl_queries
from app.services.crawler.query_agent import build_queries, extract_asset_terms


settings = get_settings()


def build_asset_metadata(asset: Asset) -> dict[str, object]:
    inferred = extract_asset_terms(asset.name)
    return {
        **inferred,
        "asset_id": asset.id,
        "name": asset.name,
        "title": inferred.get("title") or asset.name,
        "original_filename": asset.original_filename,
        "organization": asset.organization.name if asset.organization else None,
        "event": asset.organization.name if asset.organization else None,
    }


def crawl_asset(asset: Asset, query_count: int | None = None) -> dict[str, object]:
    metadata = build_asset_metadata(asset)
    queries = build_queries(metadata, n=query_count or settings.crawler_query_count)
    candidates = crawl_queries(queries)
    return {
        "asset_id": asset.id,
        "queries": queries,
        "candidate_count": len(candidates),
        "candidates": [candidate.to_dict() for candidate in candidates],
    }


def crawl_asset_meta(asset_meta: dict[str, object], query_count: int | None = None) -> dict[str, object]:
    queries = build_queries(asset_meta, n=query_count or settings.crawler_query_count)
    candidates = crawl_queries(queries)
    return {
        "asset_id": asset_meta.get("asset_id"),
        "queries": queries,
        "candidate_count": len(candidates),
        "candidates": [candidate.to_dict() for candidate in candidates],
    }


def crawl_asset_by_id(asset_id: int, query_count: int | None = None) -> dict[str, object]:
    db = get_session()
    try:
        asset = db.get(Asset, asset_id)
        if asset is None:
            raise ValueError(f"Asset {asset_id} not found")
        return crawl_asset(asset, query_count=query_count)
    finally:
        db.close()


def crawl_completed_assets(limit: int = 25, query_count: int | None = None) -> list[dict[str, object]]:
    db = get_session()
    try:
        assets = (
            db.query(Asset)
            .filter(Asset.status == "completed")
            .order_by(Asset.created_at.desc())
            .limit(limit)
            .all()
        )
        return [crawl_asset(asset, query_count=query_count) for asset in assets]
    finally:
        db.close()
