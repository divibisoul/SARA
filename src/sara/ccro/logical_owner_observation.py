"""Bounded owner-native observation: actual Vagus effects use existing logical source.
No recursive observation on event consumption, no alternate transport, no retry.
"""
import hashlib,json,queue,threading
from copy import deepcopy

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()

class LogicalOwnerObservations:
    def __init__(self,source_factory):
        self.sources={owner:source_factory(owner) for owner in ("SARA","CCRO")}
        self.pending=queue.Queue(32);self.lock=threading.Lock();self.states={}
        self.closed=False;self.thread=threading.Thread(target=self._run,daemon=True);self.thread.start()
    def submit(self,owner,origin,corr,payload,receipt):
        if self.closed or owner not in self.sources or receipt.get("state")!="APPLIED" or receipt.get("before")==receipt.get("after"):return
        cycle=digest([owner,origin,"soul.vagus.regulate@1.0.0",corr])
        def phase(name,state,value,measure):
            return {"phase":name,"outcome":"OBSERVED","evidence":{"artifact_sha256":digest(value),"scope":"PROCESS_LOCAL_NATIVE_VAGUS_ADMISSION_ONLY","state":state,"measure":measure}}
        data={"kind":"ccro.sandhi.observation@1.0.0","cycle_id":cycle,"next_cycle_id":digest(["next",cycle]),"prior_fruit_id":None,
              "operation":"soul.vagus.regulate@1.0.0","operation_correlation_id":corr,
              "fruit_poles":{"structuring":"Owner native admission contract","manifesting":"Measured scoped admission change"},
              "phases":[phase("BEGINNING","INPUT_RECEIVED",payload,{"factor":payload["processingRateFactor"]}),
                        phase("MIDDLE","VALIDATED_AND_ROUTED",{"origin":origin,"owner":owner,"corr":corr,"subscriber":True},{"subscriberConfirmed":True}),
                        phase("END","EFFECT_APPLIED",receipt,{"before":receipt["before"],"after":receipt["after"],"ttlSeconds":receipt["ttl_seconds"]})]}
        with self.lock:
            if cycle in self.states or len(self.states)>=4096:return
            self.states[cycle]={"state":"PENDING"}
            try:self.pending.put_nowait((owner,deepcopy(data)))
            except queue.Full:self.states[cycle]={"state":"CAPACITY"}
    def _run(self):
        while not self.closed:
            try:owner,data=self.pending.get(timeout=.1)
            except queue.Empty:continue
            cycle=data["cycle_id"]
            try:
                response=self.sources[owner].publish("CCRO" if owner=="SARA" else "SARA",data)
                sandhi=response.get("evidence",{}).get("sandhi")
                status={"state":"SANDHI_RESULT_RECEIVED","sandhi":sandhi} if response.get("state")=="CONSUMED" and isinstance(sandhi,dict) else {"state":"UNCONFIRMED"}
            except Exception:status={"state":"UNCONFIRMED"}
            with self.lock:self.states[cycle]=status
            print("SANDHI_LOGICAL_OWNER_STATUS "+json.dumps({"owner":owner,"cycle_id":cycle,**status},ensure_ascii=False),flush=True)
            self.pending.task_done()
    def close(self):
        self.closed=True
        self.thread.join(.2)
        for source in self.sources.values():source.close()
