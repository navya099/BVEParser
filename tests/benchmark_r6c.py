"""Synthetic route benchmark. Each length runs in a fresh Python process."""
import argparse, contextlib, functools, json, os, subprocess, sys, tempfile, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def make_route(path, km):
    lines=['With Track','0, .Pitch 0, .Curve 0;0, .RailStart 1;4;0;0']
    for s in range(1000,km*1000,1000):
        r=(0,1500,0,-1500)[s//1000%4]; p=(0,10,0,-10)[s//1000%4]
        lines.append(f'{s}, .Pitch {p}, .Curve {r};0')
    lines.append(f'{km*1000}, .Curve 0;0, .Pitch 0, .RailEnd 1;4;0')
    path.write_text('\n'.join(lines)+'\n',encoding='ascii')
def worker(project,route,dest,repeat):
    sys.path.insert(0,str(project))
    from RouteLoader import RouteLoader
    from Plugins.RouteCsvRw.CsvRwRouteParser import Parser
    from Plugins.RouteCsvRw.RouteData import RouteData
    from expor_module.exporter import BVEExporter
    from expor_module.writers import select_writers, DEFAULT_FORMATS
    import gc
    timing={}
    def wrap(cls,name):
        old=getattr(cls,name)
        @functools.wraps(old)
        def timed(*a,**kw):
            t=time.perf_counter()
            try: return old(*a,**kw)
            finally: timing[name]=timing.get(name,0)+time.perf_counter()-t
        setattr(cls,name,timed)
    for m in ('preprocess_split_into_expressions','preprocess_chr_rnd_sub','preprocess_sort_by_track_position','parse_route_for_data','parse_route_for_data2','apply_route_data'): wrap(Parser,m)
    wrap(RouteData,'create_missing_blocks')
    def rss():
        try:
            import resource
            return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/(1024**2 if sys.platform=='darwin' else 1024)
        except ImportError: return None
    def current_rss():
        try: return int(Path('/proc/self/statm').read_text().split()[1])*os.sysconf('SC_PAGE_SIZE')/1024**2
        except (OSError,AttributeError,ValueError): return None
    runs=[]
    for i in range(repeat):
        timing.clear(); start=time.perf_counter(); loader=RouteLoader(str(route))
        try:
            ok,err=loader.load(); assert ok,err
            load=time.perf_counter()-start; data=loader.current_route.route_data; exporter=BVEExporter(str(dest))
            t=time.perf_counter(); snapshot=exporter.extract(data,loader.current_route); extract=time.perf_counter()-t
            for writer in select_writers((*DEFAULT_FORMATS,'dxf_detail')):
                t=time.perf_counter(); writer.write(snapshot,str(dest)); timing[type(writer).__name__]=time.perf_counter()-t
            row=dict(load_s=load,extract_s=extract,total_s=time.perf_counter()-start,blocks=len(data.Blocks),alignments=len(snapshot.alignments),rails=len(snapshot.rails),peak_rss_mib=rss(),**timing)
        finally: loader.close()
        del snapshot,data,loader,exporter; gc.collect(); row['after_gc_rss_mib']=current_rss(); runs.append(row)
    return runs
def main():
    p=argparse.ArgumentParser(); p.add_argument('--project',type=Path,default=ROOT); p.add_argument('--km',type=int,nargs='+',default=[10,50,100,300,500]); p.add_argument('--repeat',type=int,default=1); p.add_argument('--worker',nargs=2,type=Path); args=p.parse_args()
    if args.worker:
        with contextlib.redirect_stdout(sys.stderr): rows=worker(args.project.resolve(),*args.worker,args.repeat)
        print(json.dumps(rows)); return
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp); (root/'Railway/Route').mkdir(parents=True); (root/'Railway/Object').mkdir()
        for km in args.km:
            route=root/'Railway/Route'/f'{km}km.csv'; make_route(route,km); dest=root/'out';dest.mkdir(exist_ok=True)
            cmd=[sys.executable,__file__,'--project',str(args.project.resolve()),'--repeat',str(args.repeat),'--worker',str(route),str(dest)]
            result=subprocess.run(cmd,capture_output=True,text=True,timeout=240)
            if result.returncode: raise RuntimeError(result.stderr+result.stdout)
            print(json.dumps({'km':km,'runs':json.loads(result.stdout)}),flush=True)
if __name__=='__main__':main()
