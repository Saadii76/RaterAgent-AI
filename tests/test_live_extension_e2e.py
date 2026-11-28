"""A full Python -> Chrome extension -> custom slider -> verified form test.

The page is mock RaterHub HTML intercepted in a fresh disposable Chromium profile.
NEVER connects to a real RaterHub account or submits a real task.
"""
import asyncio
import shutil
import socket
from pathlib import Path
from threading import Thread
import time
import pytest
import uvicorn
from playwright.async_api import async_playwright

from agent import live_bridge as bridge

ROOT=Path(__file__).resolve().parents[1]
HTML="""<!doctype html><html><head><title>Rater Hub Task Fixture</title>
<style>
body{font:16px Arial;padding:60px}
.ewok-buds-card{border:1px solid #aaa;padding:12px;margin:10px;width:350px}
.evl-slider2-slider{width:150px;height:20px;border:1px solid #777;background:#ddd}
textarea{display:none;width:300px}button{margin:12px}
</style></head><body>
<div>Query: if my son already has his school schedule, must I register?</div>
<div id="left.result.0" class="ewok-buds-card ewok-buds-result">
  <div class="ewok-buds-result-html"><a href="https://example.org/">Official school district guidance for returning students</a></div>
  <div id="ewok-buds-validation-slider-left-0-0"><div class="evl-slider2">
    <input name="left.result.0.stars" type="hidden" class="evl-slider2-value-field"/>
    <div class="evl-slider2-slider" data-kind="nm"></div></div></div>
  <div id="ewok-buds-validation-slider-left-0-1"><div class="evl-slider2">
    <input name="left.result.0.pagequality" type="hidden" class="evl-slider2-value-field"/>
    <div class="evl-slider2-slider" data-kind="pq"></div></div></div>
  <a class="ewok-buds-comment-link" href="#">Comment</a>
  <textarea id="ewok-buds-comment-left-0" name="left.result.0.comment"></textarea>
</div>
<button id="submit" onclick="window.SUBMIT_COUNT=(window.SUBMIT_COUNT||0)+1">Submit</button>
<button id="stop">Submit and Stop Rating</button><button id="cancel">Cancel</button>
<script>
document.querySelectorAll(".evl-slider2-slider").forEach(el=>{
 el.addEventListener("mousedown",e=>{
  const b=el.getBoundingClientRect();
  const v=Math.max(0,Math.min(5,Math.round((e.clientX-b.left)/b.width*10)/2));
  el.parentElement.querySelector("input").value=String(v);
 });
});
document.querySelectorAll(".ewok-buds-comment-link").forEach(a=>a.onclick=e=>{
 e.preventDefault();a.nextElementSibling.style.display="block";
});
</script>
</body></html>"""


def test_browser_extension_fills_mocked_custom_raterhub_sliders(tmp_path,monkeypatch):
    bridge.reset_memory()
    bridge_private=tmp_path/"private"
    extension=tmp_path/"extension"
    shutil.copytree(ROOT/"extension",extension,ignore=shutil.ignore_patterns("config.js"))
    monkeypatch.setattr(bridge,"PRIVATE",bridge_private)
    monkeypatch.setattr(bridge,"TOKEN_FILE",bridge_private/"token.txt")
    monkeypatch.setattr(bridge,"STATE_FILE",bridge_private/"state.json")
    monkeypatch.setattr(bridge,"EXTENSION_CONFIG",extension/"config.js")
    bridge.create_token()

    # Pick a free localhost port and rewrite ONLY the disposable test copy.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    bg=extension/"background.js"
    bg.write_text(bg.read_text().replace("127.0.0.1:8765",f"127.0.0.1:{port}"),encoding="utf-8")
    manifest=extension/"manifest.json"
    manifest.write_text(manifest.read_text().replace("127.0.0.1:8765",f"127.0.0.1:{port}"),encoding="utf-8")

    server=uvicorn.Server(uvicorn.Config(bridge.app,host="127.0.0.1",port=port,log_level="error"))
    thread=Thread(target=server.run,daemon=True)
    thread.start()
    for _ in range(60):
        if server.started:break
        time.sleep(.1)
    assert server.started

    async def scenario():
        async with async_playwright() as p:
            # Chromium supports MV3 extensions in fresh persistent contexts.
            context=await p.chromium.launch_persistent_context(
                str(tmp_path/"chromium"),headless=True,channel="chromium",
                args=[f"--disable-extensions-except={extension}",f"--load-extension={extension}"])
            async def page_reply(route):
                await route.fulfill(body=HTML,content_type="text/html")
            await context.route("https://www.raterhub.com/**",page_reply)
            page=await context.new_page()
            url="https://www.raterhub.com/evaluation/rater/task/show?taskIds=123456789"
            await page.goto(url)
            # The new agent is completely invisible inside the task page.
            assert await page.locator('[id^="rateragent-supervised-"]').count()==0
            for _ in range(80):
                if "123456789" in bridge.snapshots:break
                await asyncio.sleep(.15)
            assert "123456789" in bridge.snapshots
            assert bridge.snapshots["123456789"]["cards"][0]["id"]=="L1"
            # Live calibration is disabled: the site can persist test ratings
            # even after reload, so the production UI contains only draft fill.
            assert await page.locator("#rateragent-supervised-calibrate").count()==0
            assert await page.locator('input[name="left.result.0.stars"]').input_value()==""
            comment="The official page offers enrollment steps but does not establish whether a class schedule confirms registration."
            bridge.install_draft("123456789",{"L1":{
                "needs":3.5,"quality":4.0,"comment":comment}})
            # In production only a click on the RaterAgent Chrome toolbar icon
            # triggers the background->content message. This test simulates that
            # exact message from the extension service worker, not the page.
            worker=None
            for _ in range(60):
                worker=next((w for w in context.service_workers if w.url.startswith("chrome-extension://")),None)
                if worker:break
                await asyncio.sleep(.2)
            assert worker is not None
            for _ in range(60):
                badge=await worker.evaluate("""async () => {
                    const tabs=await chrome.tabs.query({});
                    const tab=tabs.find(t=>t.url?.includes("taskIds=123456789"));
                    if(!tab) return "";
                    return await chrome.action.getBadgeText({tabId:tab.id});
                }""")
                if badge=="READY":break
                await asyncio.sleep(.2)
            assert badge=="READY"
            accepted=await worker.evaluate("""async () => {
                const tabs=await chrome.tabs.query({});
                const tab=tabs.find(t=>t.url?.includes("taskIds=123456789"));
                return await chrome.tabs.sendMessage(tab.id,{kind:"apply-reviewed-draft"});
            }""")
            assert accepted["ok"] is True
            for _ in range(80):
                if any(event.get("kind")=="browser_fill_result" and event.get("success")
                       for event in bridge.events):break
                await asyncio.sleep(.15)
            assert any(event.get("kind")=="browser_fill_result" and event.get("success")
                       for event in bridge.events)
            assert await page.locator('[id^="rateragent-supervised-"]').count()==0
            assert await page.locator('input[name="left.result.0.stars"]').input_value()=="3.5"
            assert await page.locator('input[name="left.result.0.pagequality"]').input_value()=="4"
            assert await page.locator("#ewok-buds-comment-left-0").input_value()==comment
            assert await page.evaluate("window.SUBMIT_COUNT||0")==0
            await context.close()
    try:
        asyncio.run(scenario())
    finally:
        server.should_exit=True
        thread.join(timeout=5)
