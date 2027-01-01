import json, re, os, time, threading, ctypes
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from lupa.luajit21 import LuaRuntime

ROOT=Path(__file__).resolve().parent
def convert(v):
    if not hasattr(v,'items'):return v
    if len(v)>0 and all(isinstance(k,int) and 1<=k<=len(v) for k in v.keys()):
        return [convert(v[i]) for i in range(1,len(v)+1)]
    return {str(k):convert(x) for k,x in v.items()}

def _plan(data, progress, mode, first=1, stride=1, last=99, compact=False, repair=None):
    # Every thread owns its Lua state, job, caches and layout search.

    l=LuaRuntime()
    g=l.globals()
    g.package.path='./?.lua'
    g.package.cpath=''
    g.progress=progress

    g.d=l.table_from(data['catalog'],recursive=True)
    g.job=l.table_from(data['job'],recursive=True)
    g.job.settings.layout_search=mode
    routing=Path('routing.lua').read_text(encoding='utf8')
    economy=compact=='group3'
    if economy:
        routing=routing.replace('local tunnel_cost=4','local tunnel_cost=5')
    g.distance_field=l.execute((ROOT/'field.lua').read_text())
    l.execute('package.preload.routing=function()\n'+optimize_routes(routing)+'\nend')
    l.execute((ROOT/'shim.lua').read_text())
    s=Path('control.lua').read_text(encoding='utf8')
    if economy:
        check='local invalid_tunnels=tunnel_issues(candidate)'
        if s.count(check)!=1: raise ValueError('unsupported validation')
        s=s.replace(check,'if failures==0 then final_en=worker_surface(candidate,metadata,final_en,to_underground) end;'+check)
    if compact=='tight':
        priority,deep=repair
        g.worker_priority=l.table_from(dict.fromkeys(priority,True))
        g.worker_deep=l.table_from(dict.fromkeys(deep,True))
        for module,old,new in [('external_inputs','left-math.max(5,n+2)','left-3'),
                               ('output_flows','right+max_width+6','right+max_width+4')]:
            source=Path(module+'.lua').read_text(encoding='utf8').replace(old,new)
            l.execute('package.preload.'+module+'=function() '+source+'\nend')
        s=s.replace('layout_search.route_budget(', '6*layout_search.route_budget(')
        s=s.replace('local many_ports=#blocks_meta>=120','local many_ports=true')
        order='table.sort(tasks,function(a,b)'
        if not priority:
            score="local x=a.clearance-a.fanout*3 local y=b.clearance-b.fanout*3 if x~=y then return x<y end "
        else:
            score="""local x=a.fanout+(worker_priority[a.item] and 3 or 0)
              local y=b.fanout+(worker_priority[b.item] and 3 or 0)
              if x~=y then return x>y end """
        s=s.replace(order,order+' '+score)
        point='local sc=options.context.source_cluster;'
        s=s.replace(point,"""if worker_deep[label] then
          options.shallow=false;options.skip_field=false
          options.max_states=90000;options.heuristic_weight=1
        end """+point)
    if compact in ('bounded','bounded-wide','tight'):
        # Leave about 15% along the local input axis for connections.
        anchor='for option_index,option in ipairs(layout_options) do'
        s=s.replace(anchor,"layout_options={{gap=2,compact=1,dense=true,fluids_first=true,flow_aware=true}}\n"+anchor)
        ratio='0.55' if compact=='bounded-wide' else 'math.max(0.05,math.floor(layout_shape.ratio(settings)*17+0.5)/20)'
        if compact=='tight':
            ratio='(math.floor(layout_shape.ratio(settings)*90+0.5)/100)'
            s=s.replace('gap=2,compact=1,dense=true,fluids_first=true,flow_aware=true',
                        'gap=0,compact=1,dense=true,fluids_first=true,flow_aware=true,fluid_compact=true')
        s=s.replace('layout_shape.ratio(settings)',ratio)
        s=s.replace('if #blocks_meta>=120 and settings.distribution_mode','if settings.distribution_mode')
        end_route='    return plan,reason\n    end,true)'
        s=s.replace(end_route,"""    if not plan and route_deep_search and not settings.external_only then
          options.max_states=90000
          options.heuristic_weight=2
          plan,reason=router.plan(options)
        end
"""+end_route)
    elif compact=='ports':
        # Reserve only the port tile during packing. Routing and validation
        # still have to prove all actual belt and fluid connections.
        anchor='for option_index,option in ipairs(layout_options) do'
        s=s.replace(anchor,"""layout_options={{gap=0,compact=1,dense=true,
          arrays={pack=true,hierarchical=true,cluster_limit=6,approach=0}}}
        """+anchor)
    elif compact:
        g.job.settings.worker_pack=True
        g.job.settings.worker_fan=True
        g.edge_only=compact in ('edge','group','group2','group3')
        if compact in ('group','group2','group3'):
            g.worker_group_limit={'group':1,'group2':2,'group3':3}[compact]
            anchor='layout_planner.assign_stages(blocks_meta)'
            if s.count(anchor)!=1: raise ValueError('unsupported group placement')
            s=s.replace(anchor,'worker_moved=worker_near(all,blocks_meta,block_boundaries.translate);'+anchor)
        point='local move_ports=block_boundaries.translate'
        if s.count(point)!=1: raise ValueError('unsupported placement')
        s=s.replace(point,'worker_pack(blocks_meta,shifts,edge_only);'+point)
    anchor='for option_index,option in ipairs(layout_options) do'
    if s.count(anchor)!=1: raise ValueError('unsupported option list')
    g.bfh_first,g.bfh_stride,g.bfh_last=first,stride,last
    s=s.replace(anchor, '''for option_index=bfh_first,math.min(#layout_options,bfh_last),bfh_stride do
      local option=layout_options[option_index]''')
    marker='        best = trial'
    if s.count(marker)!=1: raise ValueError('unsupported engine')
    s=s.replace(marker,'''        best = trial
        chosen_rank={trial.beacon_count,trial.shape_rank,trial.score,option_index}
''')
    s=s.replace('if _diag_player and independent.failures>0 then', 'if independent.failures>0 then independent_failures=true end; if _diag_player and independent.failures>0 then')
    s=re.sub(r"^local function ", "function ",s,flags=re.M);run=l.execute(s[:s.index('  return all,interface_result,validation_issues,_diag_log_buffer')]+''' return all,interface_result,validation_issues,_diag_log_buffer end
    return function()
     _diag_player=player
     local cache={}
     for i=1,20000 do
     generation_work.begin(cache,6000000)
     local ok,a,b,c,d=pcall(function()generation_work.resume_pending();generation_work.replay();return build_blueprint_entities(job.recipes,job.settings)end)
     generation_work.finish()
     if i%1000==0 then progress(cache.phase or 'blocks')end
     if ok then return a,c,d,b end
     if not generation_work.is_pending(a) then error(type(a)=='table' and a[1] or a)end
     end
     error('too many steps')
    end''')
    def mark_failure(exc):
        if g.worker_group_limit:
            exc.moved_groups=len((g.worker_moved or '').split(',')) if g.worker_moved else 0
        return exc
    try:
        a,c,d,b=run()
    except Exception as exc:
        mark_failure(exc)
        raise
    finally:
        # Break references to Lua closures before the next batch.
        g.progress=None
    if g.independent_failures or len(c) or any(c[k] is not None and len(c[k]) for k in ['material_details','beacon_details']) or (c.layout_search and c.layout_search.failures):
        exc=mark_failure(ValueError('incomplete layout'))
        exc.missing={x.split(': ',1)[1].split(' at ')[0] for x in c.values()
                     if isinstance(x,str) and x.startswith('Disconnected belt input: ')}
        raise exc
    report='\n'.join(d.values())
    if g.worker_moved: report+='\n[BFH] moved groups: '+g.worker_moved
    rank=tuple(g.chosen_rank[i] for i in range(1,5)) if g.chosen_rank else ()
    return rank,report,{'entities':convert(a),'issues':convert(c),'interface':convert(b)}


LIMITS=(0,1,2,4,6,8,12,16)

def free_mb():
    class Memory(ctypes.Structure):
        _fields_=[('size',ctypes.c_uint32),('load',ctypes.c_uint32),
                  ('total',ctypes.c_uint64),('available',ctypes.c_uint64),
                  ('other',ctypes.c_uint64*5)]
    mem=Memory()
    mem.size=ctypes.sizeof(mem)
    if os.name=='nt' and ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
        return mem.available//1048576
    return 3072

def thread_limit(options,large):
    if options.get('link_mode')!='direct': return 1
    requested=options.get('worker_threads',0)
    if requested not in LIMITS:requested=0
    cores=os.cpu_count() or 1
    auto=2 if large else 4
    reserve=max(1,cores//4)
    memory=max(1,(free_mb()-1536)//(1024 if large else 512))
    return max(1,min(int(requested or auto),cores-reserve,memory))

def compute(path, progress, data=None, parallel=True):
    if data is None:data=json.loads(path.read_bytes(),parse_int=float)
    options=data['job']['settings']
    direct=options.get('link_mode')=='direct'
    thorough=direct and options.get('layout_search')=='thorough'
    recipes=data['job']['recipes']
    machines=sum(float(r['factory'].get('count') or 0) for r in recipes)
    large=len(recipes)>=12 or machines>=250
    limit=thread_limit(options,large) if parallel else 1
    started=time.perf_counter()
    notes=[]
    def attempt(task):
        moved=None
        begin=time.perf_counter()-started
        try:
            if task[-1]=='tight':
                priority,deep=set(),set()
                for step in range(4):
                    try:
                        result=_plan(data,progress,*task,repair=(priority,deep))
                        break
                    except ValueError as err:
                        missing=getattr(err,'missing',set())
                        if not missing or len(missing)>6 or step==3: raise
                        if not priority: priority.update(missing)
                        elif missing-deep: deep.update(missing)
                        else: raise
            else:
                result=_plan(data,progress,*task)
            info=str(result[0])
        except Exception as exc:
            result=None
            moved=getattr(exc,"moved_groups",None)
            info=str(exc)
        note=f'{task} thread={threading.get_native_id()} {begin:.3f}-{time.perf_counter()-started:.3f} {info}'
        return result,note,moved
    best=None
    winner_mode=None
    def run_batch(pool,tasks):
        nonlocal best,winner_mode
        # Ordered results ensure deterministic tie breaking even when jobs finish out of order.
        for task,(entry,note,moved) in zip(tasks,pool.map(attempt,tasks)):
            notes.append(note)
            if entry is not None and (best is None or entry[0]<best[0]):
                best=entry
                winner_mode=task[0]
        return moved
    with ThreadPoolExecutor(limit) as pool:
        # First try a narrow perimeter on large automatic layouts.
        # On failure the original first candidate is still available.
        if direct and machines>=250 and options.get('distribution_mode')=='containers' and not thorough:
            if all((options.get(k) or 0)>0 for k in ('max_width','max_height')):
                # A nearly square envelope also fits elongated layouts.
                w,h=options['max_width'],options['max_height']
                if len(recipes)>=24 and options.get('layout_shape')=='auto' and options.get('transfer_mode')=='auto_equipment':
                    run_batch(pool,[('normal',1,1,1,'tight')])
                if best is None and options.get('layout_shape')=='auto' and min(w,h)>=0.8*max(w,h):
                    run_batch(pool,[('normal',1,1,1,'bounded-wide')])
                if best is None:
                    run_batch(pool,[('normal',1,1,1,'bounded')])
            if best is None:
                run_batch(pool,[('normal',1,1,1,'ports')])
        if best is None and direct and large and len(recipes)>1 and not thorough and not options.get('worker_threads'):
            if len(recipes)>=12 and options.get('distribution_mode')=='containers':
                count=3
                while count and best is None:
                    variant=('group','group2','group3')[count-1]
                    moved=run_batch(pool,[('normal',1,1,1,variant)])
                    # Skip identical retries when fewer families were eligible.
                    count=max(0,min(count,moved if moved is not None else count)-1)
            if best is None:
                run_batch(pool,[('normal',1,1,1,'edge')])
        if best is not None:
            pass
        elif thorough:
            count=max(1,limit-1)
            tasks=[('thorough',i,count,99) for i in range(1,count+1)]
            run_batch(pool,tasks+[('normal',1,1,99)])
        elif limit==1:
            run_batch(pool,[('normal',1,1,99)])
        else:
            large_auto=not options.get('worker_threads') and large
            if large_auto:
                run_batch(pool,[('normal',1,1,1)])
            if best is None:
                start=2 if large_auto else 1
                run_batch(pool,[('normal',i,1,i) for i in range(start,start+limit)])
                if best is None:
                    start+=limit
                    run_batch(pool,[('normal',i,limit,99) for i in range(start,start+limit)])
        # Re-route one tighter version of the winning geometry. Keep the
        # validated original if any connection fails or the score regresses.
        if direct and not large and len(recipes)>=2 and best and best[0]:
            i=best[0][-1]
            tasks=[(winner_mode,i,1,i,True)]
            if not thorough and limit<4 and i<4 and machines<=40:
                tasks.append(('normal',4,1,4,True))
            run_batch(pool,tasks)
    header=f'limit={limit} selected={best[0] if best else None} elapsed={time.perf_counter()-started:.3f}'+chr(10)+chr(10).join(notes)
    path.with_suffix('.log').write_text(header+chr(10)+(best[1] if best else ''),encoding='utf8')
    if best is None:raise ValueError(header)
    return best[2]


def optimize_routes(routing):
    # The worker never saves a suspended search. Use dense distance fields
    # and reuse one relaxation function instead of one closure per neighbour.
    start=routing.index('    local q=saved.footprint_queue')
    end=routing.index('    saved.footprint_ready=true',start)
    routing=routing[:start]+'''    local distances=distance_field(o.context,source,target,left,top,width,math.ceil(ymax)-top+1,in_bounds)
    saved.footprint_distances=distances
'''+routing[end:]
    start=routing.index('          local function relax(x,y,locked,jump,cost)')
    end=routing.index('          local px,py=n.prev',start)
    helper=routing[start:end].replace('relax(x,y','relax(n,dx,dy,d,x,y')
    before=routing[:start]
    pivot=before.index('  -- Expansion includes directional')
    return before[:pivot]+helper+before[pivot:]+routing[end:].replace('relax(', 'relax(n,dx,dy,d,')
