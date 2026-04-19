from __future__ import annotations

from app.core.celery_app import celery_app
from app.services.crawler.crawler_pipeline import crawl_asset_by_id, crawl_asset_meta, crawl_completed_assets
from app.workers.tasks import fingerprint_candidate


@celery_app.task(name="sentinelmark.crawl_asset")
def crawl_asset_task(asset_id: int, query_count: int | None = None) -> dict[str, object]:
    return crawl_asset_by_id(asset_id=asset_id, query_count=query_count)


@celery_app.task(name="sentinelmark.crawl_completed_assets")
def crawl_completed_assets_task(limit: int = 25, query_count: int | None = None) -> list[dict[str, object]]:
    return crawl_completed_assets(limit=limit, query_count=query_count)


@celery_app.task(
    name="sentinelmark.crawl_and_detect",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=10,
    retry_kwargs={"max_retries": 3},
)
def crawl_and_detect_task(
    self,
    asset_id: int | None = None,
    asset_meta: dict[str, object] | None = None,
    query_count: int | None = None,
) -> dict[str, object]:
    if asset_id is not None:
        crawl_result = crawl_asset_by_id(asset_id=asset_id, query_count=query_count)
    elif asset_meta is not None:
        crawl_result = crawl_asset_meta(asset_meta=asset_meta, query_count=query_count)
    else:
        raise ValueError("asset_id or asset_meta is required")

    queued_jobs = 0
    for candidate in crawl_result["candidates"]:
        payload = candidate.get("url") or candidate.get("external_id")
        if not payload:
            continue
        fingerprint_candidate.delay(str(payload))
        queued_jobs += 1

    crawl_result["detection_jobs_queued"] = queued_jobs
    return crawl_result


@celery_app.task(
    name="sentinelmark.crawl_completed_assets_and_detect",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=10,
    retry_kwargs={"max_retries": 3},
)
def crawl_completed_assets_and_detect_task(
    self,
    limit: int = 25,
    query_count: int | None = None,
) -> dict[str, object]:
    crawl_results = crawl_completed_assets(limit=limit, query_count=query_count)

    queued_jobs = 0
    for crawl_result in crawl_results:
        for candidate in crawl_result["candidates"]:
            payload = candidate.get("url") or candidate.get("external_id")
            if not payload:
                continue
            fingerprint_candidate.delay(str(payload))
            queued_jobs += 1

    return {
        "asset_count": len(crawl_results),
        "detection_jobs_queued": queued_jobs,
        "results": crawl_results,
    }
