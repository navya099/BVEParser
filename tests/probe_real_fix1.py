import sys,time,random,json
sys.path.insert(0,sys.argv[1])
from RouteLoader import RouteLoader
from Plugins.RouteCsvRw.CsvRwRouteParser import Parser
old=Parser.apply_route_data
mode=sys.argv[3]
def apply(self,file_name,data,preview_only):
    fogs=[(i,b.Fog.track_position) for i,b in enumerate(data.Blocks) if b.FogDefined]
    print('COMMAND_PARSE',json.dumps({'blocks':len(data.Blocks),'fog_blocks':len(fogs),'first_fog':fogs[:3],'last_fog':fogs[-3:],'missing_objects':self.missingObjectCount,'seconds':time.perf_counter()-start}),flush=True)
    if mode=='commands':
        raise RuntimeError('FIX1 diagnostic stop before ApplyRouteData')
    return old(self,file_name,data,preview_only)
Parser.apply_route_data=apply
random.seed(42);start=time.perf_counter();loader=RouteLoader(sys.argv[2])
try:
    ok,err=loader.load();print('LOAD',ok,err,'seconds',time.perf_counter()-start,flush=True)
    if ok:
        route=loader.current_route;print('ROUTE',len(route.route_data.Blocks),len(route.Tracks),len(route.Stations),flush=True)
    sys.exit(0 if ok else 1)
finally:loader.close()
