"""File index tools (Phase 13.4): build, search, status, forget, wipe, pause, resume."""
from __future__ import annotations

from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg


@register
class IndexBuild(Tool):
    name = "index_build"
    description = ("File index banao/update karo (incremental). Sirf config `index_roots` ki text files; "
                   "secrets/browser/.git kabhi nahi. force=true par sab dobara padho.")
    risk_level = Risk.SAFE
    args_schema = {"force": arg("bool", "Sab files dobara index karo (default False = sirf nayi/badli)", default=False)}

    def run(self, force=False):
        from core import index

        st = index.build(force=bool(force))
        if st.get("paused"):
            return Result.failure(f"Index paused hai ({st.get('reason')}) — pehle `index_resume` karo.", **st)
        if not st["roots"]:
            return Result.failure(
                "index_roots khali hai — config.json mein index_roots mein folders daalo "
                "(jaise [\"E:/projects\"]), phir dobara `index_build`.", **st)
        msg = (f"Index ho gaya ({st['elapsed']}s): {st['indexed']} indexed, {st['unchanged']} unchanged, "
               f"{st['removed']} removed, {st['scanned']} scanned")
        if st["skipped_denied"]:
            msg += f", {st['skipped_denied']} denied"
        if st["skipped_big"]:
            msg += f", {st['skipped_big']} big"
        if st["skipped_binary"]:
            msg += f", {st['skipped_binary']} binary"
        if st["skipped_ext"]:
            msg += f", {st['skipped_ext']} other-ext"
        if st["truncated"]:
            msg += " (max_files cap — baqi agli dafa)"
        msg += f" | {'FTS5' if st['fts'] else 'LIKE fallback'}"
        return Result.success(msg, **st)


@register
class IndexSearch(Tool):
    name = "index_search"
    description = ("Index mein dhoondo (FTS5, LIKE fallback). Har hit: path, name, redacted snippet. "
                   "Denied/secrets wali files kabhi wapas nahi aati.")
    risk_level = Risk.SAFE
    args_schema = {
        "query": arg("str", "Kya dhoondna hai", required=True),
        "limit": arg("int", "Kitne results", default=10),
        "root": arg("str", "Sirf is folder ke andar (optional)", default=""),
    }
    rest_arg = "query"

    def run(self, query, limit=10, root=""):
        from core import index

        hits = index.search(query, limit=max(1, int(limit)), root=root or None)
        if not hits:
            st = index.status()
            if not st["exists"] or st["files"] == 0:
                return Result.failure("Index khali hai — pehle `index_build` chalao (index_roots config karo).",
                                      hits=[], count=0)
            return Result.success(f"Kuch nahi mila: {query!r} (index mein {st['files']} files)", hits=[], count=0)
        lines = [f"{len(hits)} result ({query!r}):"]
        for i, h in enumerate(hits, 1):
            lines.append(f"{i}. {h['path']}")
            if h.get("snippet"):
                lines.append(f"   {h['snippet'][:180]}")
        return Result.success("\n".join(lines), hits=hits, count=len(hits))


@register
class IndexStatus(Tool):
    name = "index_status"
    description = "Index ka haal: db size, files count, roots, FTS5 ya LIKE, paused?, battery, last build."
    risk_level = Risk.SAFE
    args_schema = {}

    def run(self):
        from core import index

        st = index.status()
        roots = st["roots"]
        lines = [
            f"Index DB: {st['db']} ({'maujood' if st['exists'] else 'nahi bana'}, {st['size_kb']} KB, {st['files']} files)",
            f"Search: {'FTS5' if st['fts'] else ('LIKE fallback' if st['exists'] else '-')} | "
            f"max file: {st['max_file_kb']} KB | ext: {st['extensions']} | deny globs: {st['deny_globs']}",
            f"Roots ({len(roots)}): " + (", ".join(roots) if roots else "khali — config `index_roots` set karo"),
        ]
        if st["paused"]:
            lines.append(f"State: PAUSED — {st['paused_reason']} (index_resume se chalu)")
        elif st["pause_reason"] == "battery":
            lines.append("State: battery par pause (index_pause_on_battery=true) — charger lagao")
        else:
            lines.append("State: chalu")
        lb = st.get("last_build") or {}
        if lb.get("at"):
            s = lb.get("stats") or {}
            lines.append(f"Last build: {lb['at']} — {s.get('indexed', 0)} indexed, {s.get('unchanged', 0)} unchanged, "
                         f"{s.get('removed', 0)} removed")
        return Result.success("\n".join(lines), **st)


@register
class IndexForget(Tool):
    name = "index_forget"
    description = "Ek file ya folder ko index se hatao (disk se nahi — sirf index se)."
    risk_level = Risk.MEDIUM
    args_schema = {"path": arg("str", "File ya folder ka path", required=True)}
    rest_arg = "path"

    def run(self, path):
        from core import index

        n = index.forget(path)
        if not n:
            return Result.failure(f"Index mein is path se kuch nahi mila: {path}", removed=0)
        return Result.success(f"Index se hata diya: {n} entries ({path}) — disk par files waise hi hain.", removed=n)


@register
class IndexWipe(Tool):
    name = "index_wipe"
    description = "Poora index DB delete karo (disk ki files nahi). Confirm leta hai."
    risk_level = Risk.MEDIUM
    args_schema = {}

    def run(self):
        from core import index

        p = index.db_path()
        ok = index.wipe()
        if not ok:
            return Result.success(f"Index DB pehle se nahi tha: {p}", removed=False)
        return Result.success(f"Index DB delete ho gaya: {p} — disk ki files safe hain. Dobara `index_build` se banega.",
                              removed=True)


@register
class IndexPause(Tool):
    name = "index_pause"
    description = "Index (build + watcher) pause karo — jab tak resume na karo kuch index nahi hoga."
    risk_level = Risk.SAFE
    args_schema = {"reason": arg("str", "Waja (optional)", default="user")}

    def run(self, reason="user"):
        from core import index

        st = index.pause(reason or "user")
        return Result.success(f"Index PAUSED — {st.get('reason')}.", paused=True)


@register
class IndexResume(Tool):
    name = "index_resume"
    description = "Index wapas chalu karo (pause / battery pause ke baad)."
    risk_level = Risk.SAFE
    args_schema = {}

    def run(self):
        from core import index

        index.resume()
        return Result.success("Index chalu — agli build/watcher pass chalega.", paused=False)
