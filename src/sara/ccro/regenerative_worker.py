"""Isolated pure DATA×ENG evaluator. Invoked with python -I -S, no SARA state.

Trust boundary: an operator supplies the local wheel path; exact archive bytes
and RECORD are checked before zipimport from a private copy. No installed
dependency, provider, ledger, inherited environment or network access is used.
This is package isolation, not an OS sandbox against a hostile trusted wheel.
"""
import base64,csv,hashlib,io,json,os,stat,sys,tempfile,zipfile
from pathlib import Path

SOURCE_COMMIT="f2be2d1372e4b7f20a75aefe5656463c99c74104"
SOURCE_TREE="9c659dad15d4b9bcbbaeb42e5acb66925b58cf09"
TESTED_CODE_TREE="56670000c76f246298ad6e9ae59a8bc7ec31f22a"
WHEEL_SHA256="fe72d4391971741030b5a1ce7a6709a3fddc96165f24f6d422ba7308cd89fc02"
MAX_INPUT=8192
MAX_OUTPUT=16384

def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()

def verified_archive(path):
    if not Path(path).is_absolute():raise ValueError("absolute wheel required")
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NONBLOCK),"rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):raise ValueError("regular wheel required")
        raw=f.read(2_000_001)
    if len(raw)>2_000_000 or hashlib.sha256(raw).hexdigest()!=WHEEL_SHA256:
        raise ValueError("wheel mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist()
        if len(names)!=len(set(names)) or len(names)>500 or sum(i.file_size for i in z.infolist())>8_000_000:
            raise ValueError("wheel record bound")
        record=[n for n in names if n.endswith(".dist-info/RECORD")]
        if len(record)!=1:raise ValueError("wheel record missing")
        rows=list(csv.reader(io.StringIO(z.read(record[0]).decode())))
        if len(rows)!=len(names) or set(r[0] for r in rows)!=set(names):
            raise ValueError("wheel record membership")
        for name,digest,size in rows:
            if name==record[0]:
                if digest or size:raise ValueError("wheel record self")
                continue
            b=z.read(name)
            expected="sha256="+base64.urlsafe_b64encode(hashlib.sha256(b).digest()).decode().rstrip("=")
            if digest!=expected or size!=str(len(b)):raise ValueError("wheel record mismatch")
    return raw

def main():
    if len(sys.argv)!=2 or not sys.flags.isolated or not sys.flags.no_site:
        raise ValueError("isolated invocation required")
    data=sys.stdin.buffer.read(MAX_INPUT+1)
    if not 0<len(data)<=MAX_INPUT:raise ValueError("input bound")
    request=json.loads(data)
    if canonical(request)!=data or set(request)!={"request","context","action_b64"}:
        raise ValueError("input shape")
    raw=verified_archive(sys.argv[1])
    with tempfile.TemporaryDirectory(prefix="soul-data-evaluator-") as d:
        wheel=Path(d)/"verified.whl";wheel.write_bytes(raw)
        sys.path.insert(0,str(wheel))
        from ccro_cycle.regenerative_contract import describe_regenerative_contract,evaluate_regenerative_contract
        action=base64.b64decode(request["action_b64"],validate=True)
        result=evaluate_regenerative_contract(request["request"],observed_action_bytes=action,**request["context"])
        output=canonical({"receipt":result,"policy":describe_regenerative_contract(),
                           "origin":{"source_commit":SOURCE_COMMIT,"source_tree":SOURCE_TREE,
                                     "tested_code_tree":TESTED_CODE_TREE,"wheel_sha256":WHEEL_SHA256,"record_valid":True}})
        if len(output)>MAX_OUTPUT:raise ValueError("output bound")
        sys.stdout.buffer.write(output)

if __name__=="__main__":
    try:main()
    except Exception:
        # Fixed status only; never expose raw inputs or filesystem details.
        sys.stderr.write("DATA_ENG_WORKER_REJECTED\n")
        sys.exit(1)
