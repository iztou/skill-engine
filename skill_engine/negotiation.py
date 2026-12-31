"""Small, explicitly negotiated client surface. Never accept identity or policy in a tool call."""
from copy import copy
import re

from . import choice_store as store, cooperation
from .service import validate
from .variants import validate_caps

FIELDS = {
    "probe": (set(), set()),
    "offer": ({"query"}, {"proof"}),
    "choose": ({"reference"}, {"part"}),
    "decline": ({"reference"}, set()),
}
PROOF = re.compile(r"q2-[a-f0-9]{48}")
SAMPLE = re.compile(r"p2-[a-f0-9]{48}")


class Gateway:
    def __init__(self, service, *, allow=(), capabilities=None, mode="guide", budget=6000,
                 reader="skill_choose", chooser_only=False):
        self.service = service
        self.allow = cooperation._allow(allow)
        if capabilities is not None:
            validate_caps(capabilities)
        self.capabilities = capabilities
        self.mode = mode
        self.budget = budget
        self.reader = reader
        self.chooser_only = chooser_only

    def ready(self, proof):
        if not self.service.workspace or not isinstance(proof, str) or not PROOF.fullmatch(proof):
            return False
        try:
            with store.database(self.service.workspace) as db:
                identity = store.scope(self.service, self.allow)
                return store.active(db) and store.verified(db, store.digest(proof), identity)
        except PermissionError:
            return False

    def route(self, query, proof="", *, strict=True, turn=None):
        verified = bool(proof and self.ready(proof))
        if strict and proof and not verified:
            raise PermissionError(store.DENIED)
        service = copy(self.service)
        if verified:
            service.lease = store.digest(proof)
        return cooperation.offer(service, query, can_choose=verified, mode=self.mode,
                                 reader=self.reader, budget=self.budget, capabilities=self.capabilities,
                                 allow=self.allow, turn=turn)

    def call(self, action, params):
        if action not in FIELDS or not isinstance(params,dict):
            raise ValueError("unknown operation")
        if self.chooser_only and action not in ("choose","decline"):
            raise PermissionError(store.DENIED)
        keys, optional = FIELDS[action]
        if not keys <= params.keys() or params.keys() - keys - optional:
            raise ValueError("unexpected arguments")
        if action == "offer":
            validate("route",{"query":params["query"]})
            if "proof" in params and (not isinstance(params["proof"],str) or not PROOF.fullmatch(params["proof"])):
                raise ValueError("expected a proof")
            return self.route(**params)
        if self.mode != "guide":
            raise PermissionError(store.DENIED)
        if action == "probe":
            return store.probe(self.service,self.allow)
        ref = params["reference"]
        part = params.get("part","start")
        if not isinstance(ref,str) or not isinstance(part,str) or not cooperation.PART.fullmatch(part):
            raise ValueError("invalid choice or part")
        if action == "choose" and SAMPLE.fullmatch(ref) and part == "start" and not self.chooser_only:
            return store.probe(self.service,self.allow,ref)
        if not store.TOKEN.fullmatch(ref):
            raise ValueError("invalid choice")
        if action == "decline":
            return cooperation.decline(self.service,ref,allow=self.allow)
        return cooperation.choose(self.service,ref,part,allow=self.allow,capabilities=self.capabilities,
                                  reader=self.reader)
