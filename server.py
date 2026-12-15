#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI + 微流控 信息咨询台 · 本地全栈服务
提供静态网页托管与实时 API（一键抓取、单篇 AI 五维精读、网页全文提取、多篇对比、多渠道推送、OPML 导出、可视化配置）。
纯 Python 3.11+ 标准库实现，零第三方依赖。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import mimetypes
import os
import sys
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import fetcher  # noqa: E402

FETCH_LOCK = threading.Lock()
DATA_LOCK = threading.Lock()


def sanitize_config_for_ui(cfg: dict) -> dict:
    llm = cfg.get("llm") or {}
    push = cfg.get("push") or {}
    em = push.get("email") or {}
    return {
        "app": cfg.get("app") or {},
        "llm": {
            "enabled": bool(llm.get("enabled")),
            "provider": llm.get("provider", "deepseek"),
            "base_url": llm.get("base_url", ""),
            "model": llm.get("model", ""),
            "api_key_set": bool((llm.get("api_key") or "").strip()),
            "api_key_mask": (llm.get("api_key", "")[:4] + "****" + llm.get("api_key", "")[-4:]) if len(llm.get("api_key", "")) > 8 else ("已配置" if llm.get("api_key") else ""),
            "ready": fetcher.llm_is_ready(cfg),
        },
        "push": {
            "enabled": bool(push.get("enabled")),
            "feishu_set": bool((push.get("feishu_webhook") or "").strip()),
            "wecom_set": bool((push.get("wecom_webhook") or "").strip()),
            "email": {
                "enabled": bool(em.get("enabled")),
                "smtp_host": em.get("smtp_host", ""),
                "smtp_port": int(em.get("smtp_port", 465)),
                "smtp_ssl": bool(em.get("smtp_ssl", True)),
                "username": em.get("username", ""),
                "password_set": bool((em.get("password") or "").strip()),
                "from_addr": em.get("from_addr", ""),
                "to_addrs": em.get("to_addrs") or [],
            },
        },
        "rss_feeds": (cfg.get("sources") or {}).get("rss_feeds") or [],
        "openalex_queries": (cfg.get("sources") or {}).get("openalex_queries") or [],
        "openalex_scholars": (cfg.get("sources") or {}).get("openalex_scholars") or [],
    }


class DeskHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, fmt: str, *args) -> None:
        if args and str(args[0]).startswith(("POST /api", "GET /api/refresh")):
            print(f"[{dt.datetime.now().strftime('%H:%M:%S')}] {fmt % args}")

    def _send_json(self, obj: dict, status: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(min(length, 16 * 1024 * 1024))
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        if path == "/api/status":
            cfg = fetcher.load_config()
            self._send_json({
                "ok": True,
                "live": True,
                "llm_ready": fetcher.llm_is_ready(cfg),
                "push_ready": bool((cfg.get("push") or {}).get("enabled")),
                "meta": fetcher.load_meta(),
            })
            return

        if path == "/api/data":
            cfg = fetcher.load_config()
            with DATA_LOCK:
                items = fetcher.load_items()
                meta = fetcher.load_meta()
                companies = fetcher.load_companies()
                events = fetcher.load_events()
            self._send_json({
                "ok": True,
                "items": items,
                "meta": meta,
                "companies": companies,
                "events": events,
                "config": sanitize_config_for_ui(cfg),
            })
            return

        if path == "/api/config":
            cfg = fetcher.load_config()
            self._send_json({"ok": True, "config": sanitize_config_for_ui(cfg)})
            return

        if path == "/api/opml":
            cfg = fetcher.load_config()
            opml = fetcher.generate_opml(cfg).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/x-opml; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="ai-microfluidics-feeds.opml"')
            self.send_header("Content-Length", str(len(opml)))
            self.end_headers()
            self.wfile.write(opml)
            return

        # 安全限制：禁止通过静态文件直接读取含密钥的 config.local.json
        if Path(path.lstrip("/")).name in ("config.local.json", ".env"):
            self.send_error(HTTPStatus.FORBIDDEN, "Forbidden")
            return

        if path in ("/", "", "/index.html"):
            page = (ROOT / "index.html").read_bytes().replace(
                b'<head>', b'<head><meta name="desk-live" content="1">', 1)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            return
        super().do_GET()

    def do_POST(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        try:
            body = self._read_json()
        except Exception as e:
            self._send_json({"ok": False, "error": f"JSON 解析失败: {e}"}, 400)
            return

        try:
            if path == "/api/items/sync":
                items = body.get("items")
                deleted_ids = set(body.get("deleted_ids") or [])
                if not isinstance(items, list):
                    self._send_json({"ok": False, "error": "items 必须为数组"}, 400)
                    return
                cfg = fetcher.load_config()
                with DATA_LOCK:
                    disk_items = fetcher.load_items()
                    disk_map = {str(x.get("id")): x for x in disk_items if x.get("id")}
                    merged_map: dict[str, dict] = {}
                    # 先保留磁盘上的最新条目（除非被显式删除），避免旧标签页误覆盖新抓取的正文与 AI 摘要
                    for did, ditem in disk_map.items():
                        if did not in deleted_ids:
                            merged_map[did] = ditem
                    for inc in items:
                        iid = str(inc.get("id") or "")
                        if not iid or iid in deleted_ids:
                            continue
                        cur = merged_map.get(iid)
                        if not cur:
                            merged_map[iid] = inc
                        else:
                            inc_u = int(inc.get("updated") or 0)
                            cur_u = int(cur.get("updated") or 0)
                            if inc_u > cur_u:
                                merged_map[iid] = inc
                            else:
                                # 仅合并用户交互态（已读/收藏/批注），不覆盖后台更新好的正文和摘要
                                cur["read"] = bool(inc.get("read")) or bool(cur.get("read"))
                                cur["star"] = bool(inc.get("star"))
                                if inc.get("notes"):
                                    cur["notes"] = inc.get("notes")
                                if inc.get("full_text") and len(inc.get("full_text", "")) > len(cur.get("full_text", "")):
                                    cur["full_text"] = inc["full_text"]
                    merged = sorted(
                        merged_map.values(),
                        key=lambda x: (x.get("date", ""), int(x.get("updated") or 0)),
                        reverse=True,
                    )
                    meta = fetcher.load_meta()
                    meta["total_items"] = len(merged)
                    meta["last_sync"] = dt.datetime.now().isoformat(timespec="seconds")
                    fetcher.save_all_data(merged, meta, cfg)
                self._send_json({"ok": True, "count": len(merged)})
                return

            if path == "/api/companies/save":
                companies = body.get("companies")
                if not isinstance(companies, list):
                    self._send_json({"ok": False, "error": "companies 必须为数组"}, 400)
                    return
                cfg = fetcher.load_config()
                with DATA_LOCK:
                    fetcher.save_companies(companies)
                    fetcher.save_all_data(fetcher.load_items(), fetcher.load_meta(), cfg)
                self._send_json({"ok": True, "count": len(companies)})
                return

            if path == "/api/refresh":
                if not FETCH_LOCK.acquire(blocking=False):
                    self._send_json({"ok": False, "error": "正在抓取中，请稍候完成"}, 409)
                    return
                try:
                    cfg = fetcher.load_config()
                    do_ai = bool(body.get("do_ai", True))
                    do_push = bool(body.get("do_push", False))
                    with DATA_LOCK:
                        meta = fetcher.run_fetch_pipeline(cfg, do_ai=do_ai, do_push=do_push)
                        items = fetcher.load_items()
                    self._send_json({"ok": True, "meta": meta, "items": items})
                finally:
                    FETCH_LOCK.release()
                return

            if path == "/api/fetch-fulltext":
                item_id = body.get("id", "")
                url = (body.get("url") or "").strip()
                with DATA_LOCK:
                    items = fetcher.load_items()
                    target = next((x for x in items if x.get("id") == item_id), None)
                if not url and target:
                    url = target.get("url") or ""
                if not url:
                    self._send_json({"ok": False, "error": "该条目没有可抓取的原文链接"}, 400)
                    return
                text = fetcher.fetch_article_fulltext(url, timeout=15)
                if not text:
                    self._send_json({"ok": False, "error": "未能从该网页提取到正文（可能受登录墙或防爬限制，建议点击“打开原文”阅读）"}, 422)
                    return
                ai_updated = None
                if target:
                    cfg = fetcher.load_config()
                    with DATA_LOCK:
                        items = fetcher.load_items()
                        for x in items:
                            if x.get("id") == item_id:
                                x["full_text"] = text
                                x["ai"] = fetcher._build_local_zh_summary(x)
                                ai_updated = x["ai"]
                                x["updated"] = int(dt.datetime.now().timestamp() * 1000)
                                break
                        fetcher.save_all_data(items, fetcher.load_meta(), cfg)
                self._send_json({"ok": True, "full_text": text, "ai": ai_updated, "length": len(text)})
                return

            if path == "/api/ai/summarize":
                cfg = fetcher.load_config()
                item_id = body.get("id", "")
                item = body.get("item")
                if not item and item_id:
                    with DATA_LOCK:
                        items = fetcher.load_items()
                        item = next((x for x in items if x.get("id") == item_id), None)
                if not item:
                    self._send_json({"ok": False, "error": "未找到目标条目"}, 404)
                    return
                ai_res = fetcher.summarize_item_with_llm(item, cfg)
                if item_id:
                    with DATA_LOCK:
                        items = fetcher.load_items()
                        for x in items:
                            if x.get("id") == item_id:
                                x["ai"] = ai_res
                                if ai_res.get("tldr"):
                                    x["sum"] = ai_res["tldr"]
                                x["updated"] = int(dt.datetime.now().timestamp() * 1000)
                                break
                        fetcher.save_all_data(items, fetcher.load_meta(), cfg)
                self._send_json({"ok": True, "ai": ai_res})
                return

            if path == "/api/ai/compare":
                cfg = fetcher.load_config()
                ids = body.get("ids") or []
                use_llm = bool(body.get("use_llm", True))
                with DATA_LOCK:
                    items = fetcher.load_items()
                selected = [x for x in items if x.get("id") in set(ids)]
                if len(selected) < 2 and isinstance(body.get("items"), list):
                    selected = body["items"]
                comp = fetcher.compare_items(selected, cfg, use_llm=use_llm)
                self._send_json({"ok": True, "comparison": comp})
                return

            if path == "/api/ai/chat":
                cfg = fetcher.load_config()
                question = str(body.get("question") or "").strip()
                scope = str(body.get("scope") or "article")
                item_id = str(body.get("item_id") or "")
                selected_text = str(body.get("selected_text") or "").strip()
                history = body.get("history") if isinstance(body.get("history"), list) else []
                with DATA_LOCK:
                    items = fetcher.load_items()
                    companies = fetcher.load_companies()
                res = fetcher.answer_ai_copilot(
                    question=question,
                    scope=scope,
                    items=items,
                    companies=companies,
                    cfg=cfg,
                    item_id=item_id,
                    selected_text=selected_text,
                    history=history,
                )
                self._send_json({"ok": True, **res})
                return

            if path == "/api/ai/briefing":
                cfg = fetcher.load_config()
                use_llm = bool(body.get("use_llm", True))
                with DATA_LOCK:
                    items = fetcher.load_items()
                    meta = fetcher.load_meta()
                    briefing = fetcher.build_executive_briefing(items, cfg, use_llm=use_llm)
                    meta["briefing"] = briefing
                    meta["daily_summary"] = fetcher.build_daily_summary_paragraphs(items, cfg, briefing=briefing)
                    meta["weekly_archive"] = fetcher.build_weekly_archive(items)
                    fetcher.save_all_data(items, meta, cfg)
                self._send_json({"ok": True, "briefing": briefing, "meta": meta})
                return

            if path == "/api/push":
                cfg = fetcher.load_config()
                with DATA_LOCK:
                    items = fetcher.load_items()
                results = fetcher.push_daily_digest(items, cfg, force=True)
                if not results:
                    self._send_json({"ok": False, "error": "尚未配置任何推送渠道（请在系统设置中填写飞书、企业微信 Webhook 或邮箱 SMTP）"}, 400)
                    return
                self._send_json({"ok": True, "results": results})
                return

            if path == "/api/config":
                patch: dict = {}
                if "llm" in body and isinstance(body["llm"], dict):
                    llm_in = body["llm"]
                    llm_patch = {
                        "enabled": bool(llm_in.get("enabled")),
                        "provider": str(llm_in.get("provider") or "deepseek"),
                        "base_url": str(llm_in.get("base_url") or "").strip(),
                        "model": str(llm_in.get("model") or "").strip(),
                    }
                    # 仅当用户输入了新 Key 时才覆盖，留空保持原 Key 不变
                    if (llm_in.get("api_key") or "").strip():
                        llm_patch["api_key"] = llm_in["api_key"].strip()
                    elif llm_in.get("clear_api_key"):
                        llm_patch["api_key"] = ""
                    patch["llm"] = llm_patch

                if "push" in body and isinstance(body["push"], dict):
                    p_in = body["push"]
                    p_patch: dict = {"enabled": bool(p_in.get("enabled"))}
                    if (p_in.get("feishu_webhook") or "").strip():
                        p_patch["feishu_webhook"] = p_in["feishu_webhook"].strip()
                    elif p_in.get("clear_feishu"):
                        p_patch["feishu_webhook"] = ""
                    if (p_in.get("wecom_webhook") or "").strip():
                        p_patch["wecom_webhook"] = p_in["wecom_webhook"].strip()
                    elif p_in.get("clear_wecom"):
                        p_patch["wecom_webhook"] = ""
                    if isinstance(p_in.get("email"), dict):
                        e_in = p_in["email"]
                        to_raw = e_in.get("to_addrs", "")
                        to_list = to_raw if isinstance(to_raw, list) else [x.strip() for x in str(to_raw).split(",") if x.strip()]
                        e_patch = {
                            "enabled": bool(e_in.get("enabled")),
                            "smtp_host": str(e_in.get("smtp_host") or "").strip(),
                            "smtp_port": int(e_in.get("smtp_port") or 465),
                            "smtp_ssl": bool(e_in.get("smtp_ssl", True)),
                            "username": str(e_in.get("username") or "").strip(),
                            "from_addr": str(e_in.get("from_addr") or "").strip(),
                            "to_addrs": to_list,
                        }
                        if (e_in.get("password") or "").strip():
                            e_patch["password"] = e_in["password"].strip()
                        p_patch["email"] = e_patch
                    patch["push"] = p_patch

                if "rss_feeds" in body and isinstance(body["rss_feeds"], list):
                    patch.setdefault("sources", {})["rss_feeds"] = body["rss_feeds"]

                new_cfg = fetcher.save_local_config(patch)
                # 同步刷新 OPML
                fetcher.DATA_DIR.mkdir(parents=True, exist_ok=True)
                fetcher.OPML_PATH.write_text(fetcher.generate_opml(new_cfg), encoding="utf-8")
                self._send_json({"ok": True, "config": sanitize_config_for_ui(new_cfg)})
                return

            self._send_json({"ok": False, "error": f"未知接口: {path}"}, 404)
        except Exception as e:
            self._send_json({"ok": False, "error": str(e)}, 500)


def _start_auto_daily_fetch(cfg: dict) -> None:
    """后台守护线程：每天自动检测一次，若今日尚未抓取则静默补抓（无需人工点击）。"""
    app_cfg = cfg.get("app") or {}
    if app_cfg.get("auto_daily_fetch") is False:
        return

    def _worker() -> None:
        import time
        # 启动后稍等 8 秒，避免阻塞首屏打开
        time.sleep(8)
        while True:
            try:
                cur_cfg = fetcher.load_config()
                if (cur_cfg.get("app") or {}).get("auto_daily_fetch") is not False:
                    meta = fetcher.load_meta()
                    last_d = str(meta.get("last_fetch") or "")[:10]
                    today_s = dt.date.today().isoformat()
                    if last_d < today_s:
                        if FETCH_LOCK.acquire(blocking=False):
                            try:
                                print(f"[{dt.datetime.now().strftime('%H:%M:%S')}] 自动每日抓取触发（上次抓取：{last_d or '无'}）...")
                                res = fetcher.run_fetch_pipeline(cur_cfg, do_ai=True, do_push=False)
                                print(f"[{dt.datetime.now().strftime('%H:%M:%S')}] 自动抓取完成：累计 {res.get('total_items', 0)} 条，本次新增 {res.get('new_items', 0)} 条。")
                            finally:
                                FETCH_LOCK.release()
            except Exception as e:
                print(f"[{dt.datetime.now().strftime('%H:%M:%S')}] 自动每日抓取异常：{e}")
            # 每 15 分钟检查一次（跨零点后自动抓次日新内容）
            time.sleep(900)

    t = threading.Thread(target=_worker, name="AutoDailyFetch", daemon=True)
    t.start()


def main() -> None:
    parser = argparse.ArgumentParser(description="AI + 微流控 信息咨询台本地服务")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--open", action="store_true", help="启动后自动在默认浏览器打开")
    parser.add_argument("--fetch-if-empty", action="store_true", help="若尚无数据则自动执行首次抓取")
    args = parser.parse_args()

    cfg = fetcher.load_config()
    port = args.port or int(cfg.get("app", {}).get("port", 8765))

    if args.fetch_if_empty and not fetcher.load_items():
        print("首次启动未发现本地数据，正在自动执行初始多源抓取...")
        fetcher.run_fetch_pipeline(cfg, do_ai=False, do_push=False)

    _start_auto_daily_fetch(cfg)

    mimetypes.add_type("application/javascript", ".js")
    srv = None
    for cand in [port, 18765, 18766, 18768, 28765, 0]:
        try:
            srv = ThreadingHTTPServer((args.host, cand), DeskHandler)
            port = srv.server_address[1]
            break
        except OSError:
            continue
    if srv is None:
        raise RuntimeError("无法绑定任何本地端口")
    url = f"http://{args.host}:{port}/"
    print(f"信息咨询台已启动：{url}")
    print("按 Ctrl+C 停止服务。")
    if args.open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止。")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
