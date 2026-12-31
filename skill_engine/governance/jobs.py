"""One in-memory, read-only analysis per authenticated console. Only startup options select paths."""
import secrets
from threading import Lock, Thread

from ..workspace import Conflict
from . import analysis


class Jobs:
    def __init__(self, args, service=None):
        target = getattr(args, "governance_snapshot", None)
        semantic = service.index if service else None
        if not service and args.model:
            from ..semantic import SemanticIndex
            semantic = SemanticIndex(args.model.expanduser())
        self.options = dict(home=target or args.home, snapshot=bool(target),
                            evidence_home=getattr(args, "governance_evidence_home", None),
                            project=service.project if service else None,
                            workspace=None if target else args.workspace,
                            semantic=semantic)
        self.lock = Lock()
        self.job = ""
        self.result = {}

    def call(self, action, data):
        with self.lock:
            if action == "governance_status":
                if not self.job or set(data) != {"job"} or data["job"] != self.job:
                    raise ValueError("unknown analysis job")
                return self.result.copy()
            if (action != "governance_start" or set(data) != {"online"}
                    or type(data["online"]) is not bool):
                raise ValueError("invalid analysis flags")
            if self.result.get("state") == "running":
                raise Conflict("analysis already running")
            self.job = secrets.token_urlsafe(18)
            self.result = dict(state="running", message="正在准备只读分析")
            thread = Thread(target=self._run, args=(data["online"],), daemon=True, name="skill-governance")
            try:
                thread.start()
            except RuntimeError:
                self.result = {}
                raise
            return {"job": self.job}

    def _progress(self, message):
        with self.lock:
            self.result["message"] = message

    def _run(self, online):
        try:
            report = analysis.analyze(**self.options, online=online, progress=self._progress)
            result = dict(state="done", message="分析完成", report=report)
        except Exception:
            # This boundary must always leave a terminal state. Never send
            # filesystem exceptions, Git stderr or a partial report to the client.
            result = dict(state="failed", message="分析未完成。请检查目录、数据库和输入文件，或用命令行查看原因。")
        with self.lock:
            self.result = result
