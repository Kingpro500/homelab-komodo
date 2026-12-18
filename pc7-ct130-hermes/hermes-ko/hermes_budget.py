#!/usr/bin/env python3
"""Isolated Hermes/Sonnet runner. Persistent task budget covers primary and auxiliary calls."""
import fcntl,json,os,re,sys,time,threading,uuid
from pathlib import Path
PROVIDER="claude-subscription-directsdk-experimental"
MAX_CALLS=6
MAX_OUTPUT=5000
PER_CALL=800
MAX_REQUEST_BYTES=120000

class BudgetStop(SystemExit):
    def __init__(self, reason):
        self.reason=reason
        super().__init__(75)

class Budget:
    def __init__(self, root, task):
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,79}",task):
            raise ValueError("invalid task budget identity")
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.root.chmod(0o700);self.path=self.root/(task+".json")
    def reserve(self, kwargs):
        model=kwargs.get("model","")
        if model!="sonnet" and not re.fullmatch(r"claude-sonnet-[a-zA-Z0-9.-]+",model):
            raise BudgetStop("SONNET_ROUTE_REQUIRED")
        size=len(json.dumps({k:kwargs.get(k) for k in ("messages","tools")},ensure_ascii=False).encode())
        if size>MAX_REQUEST_BYTES:raise BudgetStop("REQUEST_SIZE_LIMIT")
        extra=dict(kwargs.get("extra_body") or {})
        requested=kwargs.get("max_tokens",kwargs.get("max_completion_tokens",PER_CALL))
        if not isinstance(requested,int) or isinstance(requested,bool) or requested<1:
            raise BudgetStop("INVALID_OUTPUT_CAP")
        fd=os.open(self.path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"r+") as f:
            fcntl.flock(f,fcntl.LOCK_EX);f.seek(0);raw=f.read()
            d=json.loads(raw) if raw else {"schema":1,"calls":0,"reserved_output_tokens":0,"provider":PROVIDER,"model":"sonnet"}
            if d.get("schema")!=1 or d.get("provider")!=PROVIDER:raise BudgetStop("INVALID_BUDGET_STATE")
            if any(type(d.get(k)) is not int or not 0<=d[k]<=v for k,v in [("calls",MAX_CALLS),("reserved_output_tokens",MAX_OUTPUT)]):raise BudgetStop("INVALID_BUDGET_COUNTERS")
            if d["calls"]>=MAX_CALLS:raise BudgetStop("MODEL_CALL_LIMIT")
            cap=min(requested,PER_CALL,MAX_OUTPUT-d["reserved_output_tokens"])
            if cap<1:raise BudgetStop("OUTPUT_TOKEN_LIMIT")
            d["calls"]+=1;d["reserved_output_tokens"]+=cap;d["updated_epoch"]=time.time()
            f.seek(0);json.dump(d,f);f.truncate();f.flush();os.fsync(f.fileno())
        out=dict(kwargs);out.pop("max_completion_tokens",None);out["max_tokens"]=cap
        extra.pop("max_tokens",None)
        if extra:out["extra_body"]=extra
        else:out.pop("extra_body",None)
        return out

def native_contract(text):
    import ast
    tree=ast.parse(text)
    switches={"CLAUDE_CODE_MAX_RETRIES":"0","DISABLE_AUTO_COMPACT":"1","DISABLE_COMPACT":"1"}
    env_ok=any(isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=="update"
        and all(any(k.arg==name and isinstance(k.value,ast.Constant) and k.value.value==value for k in n.keywords) for name,value in switches.items()) for n in ast.walk(tree))
    turn_ok=False
    for n in ast.walk(tree):
        if isinstance(n,ast.List):
            v=[x.value if isinstance(x,ast.Constant) else None for x in n.elts]
            turn_ok|=any(v[i:i+2]==["--max-turns","1"] for i in range(len(v)-1)) and any(v[i:i+2]==["--tools",""] for i in range(len(v)-1))
    async_ok="asyncio.to_thread(self._create, request" in text
    if not (env_ok and turn_ok and async_ok):raise BudgetStop("NATIVE_SINGLE_CALL_CONTRACT_CHANGED")

def install_guard(profile,budget):
    module=sys.modules[type(profile).__module__]
    adapter=module._directsdk
    expected=Path.home()/".hermes/plugins/claude-subscription-directsdk-experimental/directsdk.py"
    actual=Path(adapter.__file__)
    if actual.name!="directsdk.py" or actual.read_bytes()!=expected.read_bytes():raise BudgetStop("UNEXPECTED_ADAPTER")
    native_contract(actual.read_text())
    cls=adapter.Client;original=cls._create
    def guarded(self,request=None,**kwargs):
        bounded=budget.reserve(kwargs)
        if self.effective_output_cap(**bounded)!=bounded["max_tokens"]:raise BudgetStop("ADAPTER_OUTPUT_CAP_MISMATCH")
        return original(self,request,**bounded)
    cls._create=guarded
    return cls

def main():
    os.umask(0o077)
    sys.path.insert(0,str(Path.home()/".hermes/hermes-agent"))
    import hermes_bootstrap
    import hermes_cli.main
    job=json.load(sys.stdin)
    if len(job.get("prompt","").encode())>12000:raise BudgetStop("PROMPT_SIZE_LIMIT")
    task=job["budget_id"];budget=Budget(Path.home()/".hermes/state/model-budgets",task)
    sys.path.insert(0,str(Path.home()/".hermes/scripts"))
    import subprocess
    check="import sys;from pathlib import Path;sys.path.insert(0,str(Path.home()/\".hermes/scripts\"));from hermes_ko import subscription_worker_ready;sys.exit(0 if subscription_worker_ready() else 75)"
    if subprocess.run(["/usr/bin/python3","-c",check],capture_output=True,timeout=30).returncode:
        raise BudgetStop("SUBSCRIPTION_GUARD_FAILED")
    os.environ["HERMES_YOLO_MODE"]="1"
    os.environ["DISABLE_EXTRA_USAGE_COMMAND"]="1"
    os.environ["CLAUDE_CODE_MAX_RETRIES"]="0"
    os.environ["DISABLE_AUTO_COMPACT"]="1"
    os.environ["DISABLE_COMPACT"]="1"
    os.environ["PATH"]=str(Path.home()/".local/bin")+":"+os.environ.get("PATH","")
    os.environ["USER"]="hermes"
    sys.path.insert(0,str(Path.home()/".hermes/hermes-agent"))
    from providers import get_provider_profile
    profile=get_provider_profile(PROVIDER)
    if profile is None:raise BudgetStop("SUBSCRIPTION_PROVIDER_MISSING")
    cls=install_guard(profile,budget)
    from run_agent import AIAgent
    agent=AIAgent(model="sonnet",provider=PROVIDER,requested_provider=PROVIDER,
        max_iterations=4,max_tokens=PER_CALL,enabled_toolsets=["terminal"],
        skip_context_files=True,skip_memory=True,skip_background_review=True,
        save_trajectories=False,quiet_mode=True,verbose_logging=False,
        fallback_model=None,cwd=str(Path.home()/"homelab-komodo"),
        session_id="bounded-"+task+"-"+uuid.uuid4().hex[:8],
        run_budget_seconds=240)
    if not isinstance(agent.client,cls):raise BudgetStop("UNGUARDED_CLIENT")
    if job.get("probe_only"):
        print("GUARDED_SONNET_CLIENT_READY");return
    result=agent.run_conversation(job["prompt"])
    print(result.get("final_response") or "NO_FINAL_RESPONSE")
    print("BUDGET_PROOF "+budget.path.read_text())

if __name__=="__main__":
    try:main()
    except BudgetStop as e:
        print("MODEL_BUDGET_STOP "+e.reason,flush=True)
        sys.exit(75)
