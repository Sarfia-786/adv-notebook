"""SurrealDB repository, revokable HMAC RSS token signer, and RFC RSS 2.0/iTunes XML compiler for R41-F53."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

from api.auth_guard import get_validated_signing_secret
from core.prod_kernel import SurrealStateRepository, sha256_hex
from open_notebook.exceptions import AuthenticationError, InvalidInputError
from open_notebook.utils.url_validation import validate_url
from research.podcast_rss_feeds.chaptered_podcast_rss_feed_private_exec_briefing_push_schema import (
    FEATURE_ID,
    PodcastRssEpisode,
)

TABLE_NAME = "adv_notebook_podcast_rss_feeds_f53"


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(token: str) -> bytes:
    pad = "=" * (-len(token) % 4)
    return base64.urlsafe_b64decode(token + pad)


async def validate_episodes_and_urls(episodes: list[PodcastRssEpisode]) -> int:
    """Validate enclosure/citation URLs (SSRF-safe) and monotonic chapter timestamps.

    Returns total chapter count across all episodes.
    """
    seen_ids: set[str] = set()
    total_chapters = 0
    for ep in episodes:
        if ep.episode_id in seen_ids:
            raise InvalidInputError(f"Duplicate episode_id '{ep.episode_id}'.")
        seen_ids.add(ep.episode_id)
        try:
            await validate_url(ep.enclosure_url, "podcast_rss_enclosure")
        except Exception as exc:
            raise InvalidInputError(
                f"Episode '{ep.episode_id}' enclosure_url blocked by SSRF policy: {exc}"
            ) from exc

        prev_start = -1
        for ch in ep.chapters:
            if ch.start_ms >= ep.duration_ms:
                raise InvalidInputError(
                    f"Chapter '{ch.title}' start_ms ({ch.start_ms}) must be < episode duration_ms ({ep.duration_ms})."
                )
            if ch.start_ms <= prev_start:
                raise InvalidInputError(
                    f"Episode '{ep.episode_id}' chapters must have strictly increasing start_ms."
                )
            prev_start = ch.start_ms
            if ch.citation_url:
                try:
                    await validate_url(ch.citation_url, "podcast_rss_chapter")
                except Exception as exc:
                    raise InvalidInputError(
                        f"Chapter '{ch.title}' citation_url blocked by SSRF policy: {exc}"
                    ) from exc
            total_chapters += 1
    return total_chapters


def mint_revokable_rss_token(
    *,
    tenant_id: str,
    run_id: str,
    subscriber_id: str,
    token_epoch: int,
    ttl_days: int,
) -> tuple[str, str]:
    """Mint a revokable HMAC-SHA256 feed token bound to tenant, run, subscriber, and epoch."""
    secret = get_validated_signing_secret()
    expires_dt = datetime.now(timezone.utc) + timedelta(days=ttl_days)
    exp_ts = int(expires_dt.timestamp())
    claims = {
        "tid": tenant_id,
        "rid": run_id,
        "sub": subscriber_id,
        "ep": token_epoch,
        "exp": exp_ts,
    }
    body_b64 = _b64url_encode(
        json.dumps(claims, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )
    sig = hmac.new(secret, body_b64.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = _b64url_encode(sig)
    return f"rss1.{body_b64}.{sig_b64}", expires_dt.isoformat()


def verify_revokable_rss_token(
    *,
    token: str,
    expected_tenant_id: str,
    expected_run_id: str,
    expected_epoch: int,
) -> dict[str, object]:
    """Verify HMAC signature, expiration, tenant/run binding, and active token_epoch."""
    if not token or not token.startswith("rss1."):
        raise AuthenticationError("Invalid RSS feed token format.")
    parts = token.split(".")
    if len(parts) != 3:
        raise AuthenticationError("Malformed RSS feed token.")
    _, body_b64, sig_b64 = parts
    secret = get_validated_signing_secret()
    expected_sig = _b64url_encode(
        hmac.new(secret, body_b64.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(sig_b64, expected_sig):
        raise AuthenticationError("RSS feed token signature verification failed.")
    try:
        claims = json.loads(_b64url_decode(body_b64).decode("utf-8"))
    except Exception as exc:
        raise AuthenticationError("Corrupt RSS feed token payload.") from exc
    if int(claims.get("exp", 0)) < int(time.time()):
        raise AuthenticationError("RSS feed token has expired.")
    if claims.get("tid") != expected_tenant_id or claims.get("rid") != expected_run_id:
        raise AuthenticationError("RSS feed token scope mismatch.")
    if int(claims.get("ep", -1)) != expected_epoch:
        raise AuthenticationError("RSS feed token has been revoked.")
    return dict(claims)


def _format_itunes_duration(duration_ms: int) -> str:
    total_sec = max(1, duration_ms // 1000)
    hours, rem = divmod(total_sec, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def render_podcast_rss_xml(
    *,
    feed_title: str,
    subscriber_id: str,
    run_id: str,
    episodes: list[PodcastRssEpisode],
) -> tuple[str, str]:
    """Compile RFC RSS 2.0 + Apple iTunes + Podlove Simple Chapters XML."""
    items_xml: list[str] = []
    for ep in episodes:
        chapter_tags: list[str] = []
        for ch in ep.chapters:
            sec = ch.start_ms / 1000.0
            hh = int(sec // 3600)
            mm = int((sec % 3600) // 60)
            ss = sec % 60
            href_attr = f' href="{escape(ch.citation_url)}"' if ch.citation_url else ""
            chapter_tags.append(
                f'        <psc:chapter start="{hh:02d}:{mm:02d}:{ss:06.3f}" '
                f'title="{escape(ch.title)}"{href_attr} />'
            )
        chapters_block = (
            '      <psc:chapters version="1.2">\n'
            + "\n".join(chapter_tags)
            + "\n      </psc:chapters>"
        )
        items_xml.append(
            "    <item>\n"
            f'      <guid isPermaLink="false">{escape(run_id)}:{escape(ep.episode_id)}</guid>\n'
            f"      <title>{escape(ep.title)}</title>\n"
            f"      <description>{escape(ep.summary)}</description>\n"
            f'      <enclosure url="{escape(ep.enclosure_url)}" length="{ep.enclosure_bytes}" type="audio/mpeg" />\n'
            f"      <itunes:duration>{_format_itunes_duration(ep.duration_ms)}</itunes:duration>\n"
            f"{chapters_block}\n"
            "    </item>"
        )

    xml_str = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" '
        'xmlns:psc="http://podlove.org/simple-chapters">\n'
        "  <channel>\n"
        f"    <title>{escape(feed_title)}</title>\n"
        f"    <description>Private executive research briefing feed for {escape(subscriber_id)}.</description>\n"
        "    <itunes:block>yes</itunes:block>\n"
        + "\n".join(items_xml)
        + "\n  </channel>\n</rss>\n"
    )
    return xml_str, sha256_hex(xml_str)


class PodcastRssFeedRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F53 private podcast RSS feeds."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
