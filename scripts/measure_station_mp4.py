"""Scratch: CPU and frame rate of the station recording under a CPU quota. Not for main."""
import json, os, subprocess, sys, threading, time, shutil
from concurrent.futures import ThreadPoolExecutor
R=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0]=[R,R+"/tests"]
import conftest, test_station_mp4 as T
os.environ["PACK_MP4_STATIONS"]="S1"
st=T.Station(conftest.A); os.makedirs("out",exist_ok=True)
CAM=["--use-fake-device-for-media-stream","--use-file-for-fake-video-capture=/tmp/cam%s.mjpeg"]
def one(job):
    name,sid,quota,extra=job; unit="ps-"+name; samples=[]; stop=[0]
    f="/sys/fs/cgroup/system.slice/%s.scope/cpu.stat"%unit
    def mon():
        while not stop[0]:
            try: samples.append((time.time(),int(open(f).read().split()[1])))
            except Exception: pass
            time.sleep(.2)
    th=threading.Thread(target=mon); th.start()
    pre=["sudo","systemd-run","--quiet","--scope","--unit="+unit,"--uid="+str(os.getuid())]+(["-p","CPUQuota=%d%%"%quota] if quota else [])
    r=st.pack(sid=sid,secs=20,flags=[x%extra if '%s' in x else x for x in CAM],prefix=pre,timeout=150); stop[0]=1; th.join()
    o={"name":name,"quota":quota,"error":r.get("error"),"status":r["status"],"tries":r.get("tries"),"play":r.get("play"),"media":r.get("media")}
    if r.get("tries") and samples:
        a,b=r["tries"][0]["from"]/1000,r["tries"][0]["to"]/1000
        w=[x for x in samples if a<=x[0]<=b]
        if len(w)>2: o["cpu_pct_of_core"]=round((w[-1][1]-w[0][1])/1e4/(w[-1][0]-w[0][0]),1)
    if r["paths"]:
        p=r["paths"][-1]; shutil.copy(p,"out/%s%s"%(name,os.path.splitext(p)[1])); o["bytes"]=len(r["data"])
        q=subprocess.run(["ffprobe","-v","error","-select_streams","v","-show_entries","stream=codec_name,profile,width,height:packet=pts_time","-of","json",p],capture_output=True,text=True)
        j=json.loads(q.stdout); s=j["streams"][0]; t=sorted(float(x["pts_time"]) for x in j["packets"] if "pts_time" in x)
        o.update(codec=s["codec_name"],profile=s.get("profile"),size="%dx%d"%(s["width"],s["height"]),frames=len(t),span=round(t[-1]-t[0],2),
                 fps=round((len(t)-1)/max(t[-1]-t[0],.01),1),max_gap=round(max(y-x for x,y in zip(t,t[1:])),2))
    print("RESULT "+json.dumps(o),flush=True); return o
jobs=[(("mp4-720" if s=="S1" else "webm-480")+"-q%d-%d"%(q,k),s,q,"720" if s=="S1" else "480") for k in (1,2) for q in (100,50,30) for s in ("S1","S2")]
with ThreadPoolExecutor(2) as ex: res=list(ex.map(one,jobs))
json.dump(res,open("out/results.json","w"),indent=1); st.srv.shutdown()
