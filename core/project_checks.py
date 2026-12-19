"""Browser checks and the user-visible preview for generated projects."""
from __future__ import annotations

import asyncio
import queue
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from core.project_preview import serve


class PreviewUnavailable(RuntimeError):
    """A host dependency failed. Rewriting the user's project won't fix it."""


@asynccontextmanager
async def _browser(headless):
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        for channel in (None, "chrome", "msedge"):
            try:
                browser = await pw.chromium.launch(channel=channel, headless=headless,
                                                   chromium_sandbox=True, timeout=12000)
                break
            except Exception as exc:
                error = str(exc).splitlines()[0]
        else:
            raise PreviewUnavailable(f"Chromium, Chrome and Edge could not start. {error}")
        try:
            yield browser
        finally:
            await asyncio.wait_for(browser.close(), 8)


async def _page(browser, url, width, height):
    async def create():
        context = await browser.new_context(viewport={"width": width, "height": height},
                                            accept_downloads=False, service_workers="block")

        async def local_only(route):
            if route.request.url.startswith(url):
                await route.continue_()
            else:
                await route.abort()

        await context.route("**/*", local_only)
        page = await context.new_page()
        page.set_default_timeout(4000)
        return page

    try:
        return await asyncio.wait_for(create(), 15)
    except asyncio.TimeoutError as exc:
        raise PreviewUnavailable("Browser opened but could not create a page in 15 seconds.") from exc


async def _exercise(page, steps):
    """Accept only a declarative user journey, never model-written test code."""
    from playwright.async_api import expect

    _, result_id, result_text = steps[-1]
    result = page.locator(f'[data-test="{result_id}"]')
    if await result.is_visible() and result_text in await result.inner_text():
        raise ValueError("The expected result was already visible before the interaction.")
    for action, target, value in steps:
        if action == "reload":
            await page.reload(wait_until="domcontentloaded")
            continue
        locator = page.locator(f'[data-test="{target}"]')
        if action == "fill":
            await locator.fill(value)
        elif action == "select":
            await locator.select_option(value)
        elif action == "click":
            await locator.click()
        elif action == "expect":
            await expect(locator).to_be_visible(timeout=3000)
            await expect(locator).to_contain_text(value, timeout=3000)


async def _verify(folder, steps):
    async with _browser(True) as browser:
        for width, height in ((390, 844), (1366, 850)):
            with serve(folder, testing=True) as url:
                page = await _page(browser, url, width, height)
                errors, assets = [], set()

                def track(response):
                    assets.add(response.url.split("?")[0])
                    if response.status >= 400:
                        errors.append(f"HTTP {response.status} {response.url}")

                page.on("response", track)
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                try:
                    response = await page.goto(url, wait_until="load", timeout=10000)
                    if not response or response.status != 200 or not (await page.title()).strip():
                        raise ValueError("The document must load with a title.")
                    await page.locator("body").wait_for(state="visible")
                    await page.wait_for_timeout(300)
                    if not {url+"app.js", url+"style.css"} <= assets:
                        raise ValueError("The browser did not load app.js and style.css.")
                    if not (await page.locator("body").inner_text()).strip():
                        raise ValueError("The body has no visible text.")
                    if await page.evaluate("document.documentElement.scrollWidth > innerWidth + 2"):
                        raise ValueError("Horizontal overflow on initial page.")
                    if errors:
                        raise ValueError(errors[0])
                    await page.screenshot(path=str(folder / f"preview-{width}.png"), timeout=5000)
                    await _exercise(page, steps)
                    await page.wait_for_timeout(300)
                    if errors:
                        raise ValueError(errors[0])
                except Exception as exc:
                    problem = errors[0] if errors else str(exc)
                    raise ValueError(f"At {width}px: {problem.replace(url, './')[:800]}") from exc
                finally:
                    await page.context.close()


def verify(folder: Path, steps):
    asyncio.run(_verify(folder, steps))


async def _display(folder, ready):
    with serve(folder) as url:
        async with _browser(False) as browser:
            page = await _page(browser, url, 1280, 800)
            response = await page.goto(url, wait_until="load", timeout=12000)
            if not response or not response.ok:
                raise RuntimeError("The visible preview did not load.")
            await page.locator("body").wait_for(state="visible")
            await page.bring_to_front()
            ready.put(url)
            closed = asyncio.Event()
            page.on("close", lambda *_: closed.set())
            browser.on("disconnected", lambda *_: closed.set())
            if not page.is_closed() and browser.is_connected():
                await closed.wait()


def show(folder: Path) -> str:
    """Release the coding agent as soon as the visible local page has loaded."""
    ready = queue.Queue()

    def display():
        try:
            asyncio.run(_display(folder, ready))
        except Exception as exc:
            ready.put(exc)

    threading.Thread(target=display, daemon=True, name="project-preview").start()
    try:
        result = ready.get(timeout=75)
    except queue.Empty as exc:
        raise PreviewUnavailable("The preview window did not respond in time.") from exc
    if isinstance(result, Exception):
        raise PreviewUnavailable(f"Could not open the preview. {str(result)[:150]}") from result
    return result
