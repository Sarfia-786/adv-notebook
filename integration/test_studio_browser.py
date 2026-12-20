"""Run against a local production build and a disposable CI database."""

import asyncio
import os
import secrets
import uuid

from playwright.sync_api import expect, sync_playwright

from api.auth_guard import hash_api_key
from open_notebook.database.repository import repo_query


async def provision(tenant: str, key: str) -> None:
    await repo_query(
        "CREATE prod_tenant_membership SET actor_id='browser', tenant_id=$tenant, roles=['viewer'], created_at='now', updated_at='now'",
        {"tenant": tenant},
    )
    await repo_query(
        "CREATE prod_api_key SET actor_id='browser', tenant_id=$tenant, lookup_hash=$hash, roles=['viewer'], created_at='now'",
        {"tenant": tenant, "hash": hash_api_key(key)},
    )


def test_studio_sign_in_and_disconnect() -> None:
    assert os.environ["SURREAL_URL"].startswith("ws://127.0.0.1:")
    assert os.environ["SURREAL_DATABASE"] == "browser"
    tenant = "browser-" + uuid.uuid4().hex
    credential = secrets.token_urlsafe(32)
    asyncio.run(provision(tenant, credential))
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                executable_path=os.getenv("CHROMIUM_PATH")
            )
            page = browser.new_page(locale="en-US")
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto("http://127.0.0.1:13001/prod-studio")
            field = page.locator("#studio-credential")
            expect(field).to_be_visible(timeout=30000)
            field.fill("invalid")
            page.get_by_role("button", name="Connect", exact=True).click()
            expect(page.get_by_text("Access denied.", exact=False)).to_be_visible()
            expect(field).to_have_value("")
            field.fill(credential)
            page.get_by_role("button", name="Connect", exact=True).click()
            disconnect = page.get_by_role("button", name="Disconnect", exact=True)
            expect(disconnect).to_be_visible()
            if page.locator("#studio-feature").count():
                expect(page.get_by_text("Read only", exact=True)).to_be_visible()
                expect(page.get_by_role("button", name="Create Run")).to_be_disabled()
            else:
                expect(
                    page.get_by_text("No feature engines are installed yet.")
                ).to_be_visible()
            assert not page.evaluate(
                "key => [localStorage, sessionStorage].some(store => JSON.stringify(store).includes(key))",
                credential,
            )
            disconnect.click()
            expect(field).to_have_value("")
            assert not errors, errors
            browser.close()
    finally:
        for table in ("prod_api_key", "prod_tenant_membership"):
            asyncio.run(
                repo_query(
                    f"DELETE {table} WHERE tenant_id=$tenant", {"tenant": tenant}
                )
            )
