import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import release


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "tools/tests").mkdir(parents=True)
        self.values = {"info.json": json.dumps({"name": release.MOD, "version": "1.0.0"}).encode(),
                       "control.lua": b"return 1\n", "README.md": b"English description\n"}
        for n, data in self.values.items():
            (self.root / n).write_bytes(data)
        (self.root / "tools/package-files.json").write_text(json.dumps(list(self.values)))

    def tearDown(self):
        self.tmp.cleanup()

    def test_crossings_preserve_other_routes_and_reject_branches(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
          local routing=require('routing')
          local c={cell_dir={},cell_kind={},occupied={},block_cells={},ug_names={},reserved_taps={},
                   source_key="0,0",target_key="7,0",endpoint_reservations={}}
          for x=2,4,2 do for y=-1,1 do
            local k=x..','..y
            c.cell_dir[k]=8;c.cell_kind[k]='belt';c.occupied[k]='route'
          end end
          local o={sx=0,sy=0,tx=7,ty=0,start_dir=4,final_dir=4,context=c,
                   target_free=true,skip_field=true,max_distance=0}
          local function tier() return "fast-underground-belt",7 end
          o.sites=routing.crossings(o,tier)
          assert(#routing.used_crossings(nil,o.sites)==0)
          local plan=assert(routing.plan(o))
          local changes=routing.used_crossings(plan,o.sites)
          assert(#changes==2 and changes[1].len==2 and changes[1].d==8)
          assert(changes[1].name=="fast-underground-belt" and c.cell_kind["2,0"]=="belt")
          assert(#routing.used_crossings({{x=2,y=0},{x=2,y=0}},o.sites)==1)
          c.block_cells["2,0"]=1
          c.cell_dir["3,0"]=4;c.cell_kind["3,0"]="belt"
          assert(not next(routing.crossings(o,tier)))
          c.cell_dir["3,0"]=nil;c.cell_kind["3,0"]=nil
          assert(not next(routing.crossings(o,function(x,y)
            return y==0 and "underground-belt" or "fast-underground-belt",5
          end)))
          c.reserved_taps["4,0"]=true
          assert(not next(routing.crossings(o,tier)))
        """)

    def test_upstream_repair_keeps_forward_flow_and_tunnel_direction(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
          local routing=require('routing')
          local o={sx=0,sy=0,tx=7,ty=0,start_dir=4,final_dir=4,reverse=true,
            max_states=100,max_distance=5,ug_name='underground-belt',
            occupied=function(x,y) if x==3 or y~=0 then return true end end,cell=function() end,
            target_free=true}
          local plan=assert(routing.plan(o))
          assert(plan[1].x==0 and plan[#plan].x==7)
          local jumps=0
          for i,p in ipairs(plan) do
            assert(p.y==0 and p.d==4)
            if p.kind=='ug_in' then
              jumps=jumps+1
              assert(p.x<3 and plan[i+1].x>3 and plan[i+1].kind=='ug_out')
            end
          end
          assert(jumps==1)
        """)

    def test_rolling_route_tasks_resume_once(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
          local work=require('generation_work')
          local cache,calls={},{}
          for tick=1,200 do
            work.begin(cache,8)
            local ok,v=pcall(function()
              work.resume_pending()
              return work.fold('tasks',20,{sum=0},function(i,last)
                return work.operation('child',function(s)
                  if not work.consume(5) then return false end
                  calls[i]=(calls[i] or 0)+1
                  return true,{sum=last.sum+i}
                end,nil,true)
              end)
            end)
            work.finish()
            if ok then
              assert(tick>1 and v.sum==210)
              for i=1,20 do assert(calls[i]==1) end
              return
            end
            assert(work.is_pending(v),tostring(v))
          end
          error('stalled')
        """)

    def test_final_product_first_shared_supplier_and_cycle(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
          local layout=require('layout')
          local levels=layout.plan({{},{},{},{},{},{}},0,{
            {source=2,target=1},{source=3,target=1},{source=3,target=2},
            {source=4,target=3},{source=5,target=4},{source=4,target=5},
            {source=6,target=5}})
          assert(levels[1]==1 and levels[2]==2 and levels[3]==2)
          assert(levels[4]==3 and levels[5]==3 and levels[6]==4)
        """)

    def test_stage_placement_replays_and_keeps_shared_supply_unique(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
          local layout=require('layout')
          local work=require('generation_work')
          local function block(output,inputs)
            local b={layout_width=5,layout_height=5,layout_left=0,layout_top=0,inputs={},
              recipe_node={products={{name=output,count=2}},ingredients={}},products={output},
              product_out={x=2,y=4},layout_output_dir=8}
            for i,name in ipairs(inputs)do
              b.inputs[i]={ingredient=name,x=i,y=0,direction=8}
              b.recipe_node.ingredients[i]={name=name,count=1}
            end
            return b
          end
          local bs={block('shared',{}),block('part',{'shared'}),block('end',{'part','shared'})}
          local function build()return layout.dense(bs,3,1,false,nil,false,8,true,nil,nil,nil,true)end
          local expected=build()
          assert(#expected==3 and expected[3].stage==1 and expected[1].stage==2 and expected[2].stage==2)
          local cache={}
          for tick=1,1000 do
            work.begin(cache,1100)
            local ok,t=pcall(function() work.resume_pending();return build()end)
            work.finish()
            if ok then
              assert(tick>1)
              for i,p in ipairs(t)do
                assert(p.x==expected[i].x and p.y==expected[i].y and p.turn==expected[i].turn)
                for j=1,i-1 do assert(math.abs(p.x-t[j].x)>=8 or math.abs(p.y-t[j].y)>=8) end
              end
              break
            end
            assert(work.is_pending(t) and tick<1000,tostring(t))
          end
          bs={block('a',{}),block('b',{}),block('c',{})}
          local t=build()
          assert(not t[1].stage and (t[1].x~=t[2].x or t[1].y~=t[2].y))
        """)

    def test_large_pool_moves_with_ports_without_overlapping_neighbors(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
          local boundary=require('block_boundaries')
          local es={{position={x=2,y=2}}}
          local outlet={x=3,y=2,flow_edge=2}
          local pool={pool_container=true,entity_first=1,entity_last=1,product_out=outlet,
            inputs={{x=1,y=2,flow_edge=1}},output_ports={outlet},
            route_bounds={left=1,right=3,top=1,bottom=3}}
          local blocks={pool,
            {output_ports={{x=90,y=30,flow_edge=1}},route_bounds={left=85,right=90,top=29,bottom=35}},
            {inputs={{x=115,y=30,flow_edge=2}},route_bounds={left=115,right=117,top=29,bottom=35}}}
          boundary.center_pools(es,blocks,6)
          local r=pool.route_bounds
          assert(r.left>96 and r.right<109 and r.top>=0 and r.bottom<=35)
          assert(es[1].position.x==r.left+1 and es[1].position.y==r.top+1)
          assert(outlet.x==r.right and pool.inputs[1].x==r.left)
        """)

    def test_footprint_field_survives_sliced_search_across_negative_coordinates(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(TOOLS.parent.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
          local work=require('generation_work')
          local router=require('routing')
          local c={block_cells={},occupied={},cell_dir={},cell_kind={},endpoint_reservations={}}
          for y=-6,5 do c.block_cells['0,'..y]=1 end
          local o={sx=-8,sy=-2,tx=8,ty=-2,start_dir=4,final_dir=4,target_free=true,
            context=c,min_x=-8,max_x=8,min_y=-6,max_y=6,max_distance=5}
          local path=assert(router.plan(o))
          local cache={}
          for i=1,1000 do
            work.begin(cache,256)
            local ok,result=pcall(router.plan,o)
            work.finish()
            if ok then
              assert(i>1 and #result==#path)
              for j,p in ipairs(path) do
                local q=result[j]
                assert(p.x==q.x and p.y==q.y and p.d==q.d and p.kind==q.kind)
                assert(p.x~=0 or p.y==6)
              end
              break
            end
            assert(work.is_pending(result) and i<1000)
          end
          c.block_cells['0,6']=1
          local result,why=router.plan(o)
          assert(not result and why=='sealed-footprint-region')
        """)

    def test_shallow_self_intersection_gets_one_bounded_cycle_retry(self):
        from lupa.lua52 import LuaRuntime
        root=TOOLS.parent.as_posix()
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(root+"/?.lua;")+"..package.path")
        lua.execute("""
          local work=require('generation_work');local calls=0
          work.operation=function(_,_,o)
            calls=calls+1
            if o.avoid_cycles then return {{x=1,y=1}} end
            return nil,'self-intersection'
          end
          local router=require('routing')
          assert(router.plan{context={},shallow=true,max_states=3000})
          assert(calls==2)
          calls=0
          work.operation=function(_,_,o)
            calls=calls+1;assert(not o.exhaustive);return nil,'self-intersection'
          end
          assert(not router.plan{context={},shallow=true,max_states=3000})
          assert(calls==2)
          calls=0
          work.operation=function()calls=calls+1;return nil,'no-path'end
          assert(not router.plan{context={},shallow=true})
          assert(calls==1)
        """)

    def test_package_is_exact_deterministic_and_excludes_private_files(self):
        (self.root / "AGENTS.md").write_text("private rules")
        (self.root / ".env").write_text("not a real secret")
        first = release.package(self.root / "out", self.values, "1.0.0")
        second = release.package(self.root / "other", self.values, "1.0.0")
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertTrue(release.zip_matches(first, self.values, "1.0.0"))
        with ZipFile(first) as z:
            self.assertEqual(len(z.namelist()), 3)
            self.assertFalse(any("AGENTS" in n or ".env" in n for n in z.namelist()))

    def test_published_version_never_overwritten(self):
        path = release.package(self.root / "out", self.values, "1.0.0")
        original = path.read_bytes()
        changed = dict(self.values, **{"control.lua": b"return 2"})
        with self.assertRaises(release.ReleaseError):
            release.package(self.root / "out", changed, "1.0.0")
        self.assertEqual(path.read_bytes(), original)

    def test_reuse_preserves_original_checked_zip_bytes(self):
        path = self.root / "out" / f"{release.MOD}_1.0.0.zip"
        path.parent.mkdir()
        with ZipFile(path, "w") as z:
            for n, data in self.values.items():
                z.writestr(f"{release.MOD}_1.0.0/" + n, data)
        before = path.read_bytes()
        self.assertEqual(release.package(path.parent, self.values, "1.0.0").read_bytes(), before)

    def test_allowlist_rejects_traversal_and_private_rules(self):
        for bad in ("../outside", "/absolute", "folder\\file", "AGENTS.md"):
            (self.root / "AGENTS.md").write_text("private")
            (self.root / "tools/package-files.json").write_text(json.dumps(list(self.values) + [bad]))
            with self.assertRaises(release.ReleaseError):
                release.files(self.root)

    def test_new_module_cannot_be_silently_omitted(self):
        (self.root / "new.lua").write_text("return 3")
        with self.assertRaises(release.ReleaseError):
            release.files(self.root)

    def test_syntax_checks_real_lua_52(self):
        release.syntax(self.values)
        with self.assertRaises(Exception):
            release.syntax({"broken.lua": b"local = nope"})

    def test_fingerprint_changes_on_bytes_and_paths(self):
        self.assertNotEqual(release.fingerprint({"a": b"same"}), release.fingerprint({"b": b"same"}))
        self.assertNotEqual(release.fingerprint({"a": b"same"}), release.fingerprint({"a": b"different"}))

    def test_cache_reuses_only_same_source_and_test_code(self):
        with patch.object(release, "DATA", self.root / "private"), patch.object(release, "PRIVATE", self.root / "no-config"), patch.object(release.Runner, "command") as command:
            r = release.Runner(root=self.root)
            r.config = {"output": str(self.root / "out")}
            r.check()
            self.assertEqual(command.call_count, 1)
            r.check()
            self.assertEqual(command.call_count, 1)
            (self.root / "tools/test_helper.py").write_text("# changed regression")
            r.check()
            self.assertEqual(command.call_count, 2)

    def test_graphify_accepts_only_explicit_gate_for_exact_commit(self):
        good = {"user": {"login": "graphify-labs[bot]"}, "commit_id": "abc", "state": "COMMENTED",
                "body": "<!-- graphify-inline:abc -->\n**No blocking issues.**\n## graphify gate\n**PASS** — objectively clean"}
        self.assertTrue(release.graphify_pass([good], "abc"))
        for update in ({"commit_id": "old"}, {"user": {"login": "someone"}},
                       {"state": "DISMISSED"}, {"body": "PASS"},
                       {"body": good["body"] + "\n**FAIL**"}, {"state": "CHANGES_REQUESTED"}):
            self.assertFalse(release.graphify_pass([{**good, **update}], "abc"), update)

    def test_graphify_real_gate_does_not_require_optional_summary_phrase(self):
        review = {"user": {"login": "graphify-labs[bot]"}, "commit_id": "abc", "state": "COMMENTED",
                  "body": "Worth a look.\n## graphify gate\n\n**PASS** - objectively clean"}
        self.assertTrue(release.graphify_pass([review], "abc"))

    def test_manual_review_is_bound_to_snapshot_and_reason(self):
        review = {"snapshot": "abc", "outcome": "PASS", "reason": "Graphify monthly quota exhausted",
                  "reviewer": "Codex", "notes": "Reviewed release changes and regressions"}
        self.assertTrue(release.manual_review_pass(review, "abc"))
        self.assertFalse(release.manual_review_pass(review, "different"))
        paused = {**review, "reason": "Graphify reviews paused"}
        self.assertFalse(release.manual_review_pass(paused, "abc"))
        self.assertTrue(release.manual_review_pass({**paused, "fallback_authorized": True}, "abc"))
        for key in review:
            self.assertFalse(release.manual_review_pass({k:v for k,v in review.items() if k != key}, "abc"))

    def test_oil_balance_adds_researched_cracking_without_liquid_surplus(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
         prototypes={recipe={
          ['heavy-oil-cracking']={categories={'chemistry'},energy=2,ingredients={{type='fluid',name='heavy-oil',amount=40},{type='fluid',name='water',amount=30}},products={{type='fluid',name='light-oil',amount=30}}},
          ['light-oil-cracking']={categories={'chemistry'},energy=2,ingredients={{type='fluid',name='light-oil',amount=30},{type='fluid',name='water',amount=30}},products={{type='fluid',name='petroleum-gas',amount=20}}}},
          entity={plant={type='assembling-machine',crafting_categories={chemistry=true},get_crafting_speed=function()return 1 end}},item={plant={place_result={name='plant'}}}}
         local force={recipes={plant={enabled=true,products={{type='item',name='plant'}}},['heavy-oil-cracking']={enabled=true,products={}},['light-oil-cracking']={enabled=true,products={}}}}
         local function f(name,amount)return {type='fluid',name=name,amount=amount,count=amount}end
         local recipes={{name='science',count=1,base_time=1,factory={name='plant',count=1},ingredients={f('petroleum-gas',130.3125),f('light-oil',2.1875)},products={{type='item',name='science',amount=1,count=1}}},
          {name='advanced-oil-processing',count=4.34375,base_time=1,factory={name='refinery',count=21.71875},ingredients={f('water',217.1875),f('crude-oil',434.375)},products={f('heavy-oil',86.875),f('light-oil',304.0625),f('petroleum-gas',130.3125)}}}
         local original=require('generation_work').copy(recipes)
         local oil=require('oil_balance');local result=oil.apply(recipes,force,{})
         assert(result.names and #result.recipes==4 and result.refineries_after<8 and result.refineries_after>7)
         local balance={};for _,r in ipairs(result.recipes)do for _,side in ipairs({'ingredients','products'})do for _,v in ipairs(r[side]or{})do if v.type=='fluid'then balance[v.name]=(balance[v.name]or 0)+(side=='products'and 1 or -1)*v.count end end end end
         for _,name in ipairs({'heavy-oil','light-oil','petroleum-gas'})do assert(math.abs(balance[name])<1e-6,name..' is unbalanced')end
         assert(recipes[2].factory.count==original[2].factory.count and recipes[1].products[1].count==1,'Original plan mutated')
         defines={wire_connector_id={circuit_red=1},control_behavior={single_fluid_box={exclusive_mode={send_segment_contents=1}}}}
         prototypes.entity.pipe={type='pipe'}
         local es={{entity_number=1,name='plant',recipe='heavy-oil-cracking',position={x=3.5,y=3.5}},{entity_number=2,name='pipe',position={x=.5,y=.5}}}
         assert(oil.control(es,{{x=0,y=0,machine=1,kind='input',fluid='heavy-oil'}},result.names)==1)
         assert(es[1].control_behavior.circuit_enabled and es[1].control_behavior.circuit_condition.first_signal.name=='heavy-oil'and #es[2].wires==1)
         local repeated=oil.apply(result.recipes,force,{});assert(repeated.names and #repeated.recipes==4,'Existing cracking must not be duplicated')
         recipes[1].factory.name='assembler';local fallback=oil.apply(recipes,force,{});assert(fallback.names,'Researched chemical plant fallback missing');recipes[1].factory.name='plant'
         local unknown=require('generation_work').copy(recipes);unknown[1].ingredients[1].rate_unknown=true;assert(not oil.apply(unknown,force,{}).names,'Unknown flow must not be guessed')
         force.recipes['light-oil-cracking'].enabled=false;assert(oil.apply(recipes,force,{}).recipes==recipes,'Unresearched recipe added')
         force.recipes['light-oil-cracking'].enabled=true;assert(oil.apply(recipes,force,{link_mode='independent'}).recipes==recipes)
         assert(oil.apply({recipes[2]},force,{}).recipes[1]==recipes[2],'Explicit refinery target changed')
        """)

    def test_pair_aligns_side_input_with_turned_output(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
         local a={layout_width=4,layout_height=4,layout_left=0,layout_top=0,product_out={x=0,y=3},
          layout_output_dir=8,products={'iron'},recipe_node={products={{name='iron',count=1}}}}
         local b={layout_width=4,layout_height=4,layout_left=0,layout_top=0,
          inputs={{ingredient='iron',x=0,y=3,direction=4}},recipe_node={ingredients={{name='iron',count=1}}}}
         local t=require('layout').dense({a,b},0,1,false,nil,false,nil,true,1)
         local work=require('generation_work')
         work.begin({},10000000)
         local actual=require('layout').dense({a,b},0,1,false,nil,false,nil,true,1)
         work.finish()
         for i,p in ipairs(t) do
          assert(actual[i].x==p.x and actual[i].y==p.y and actual[i].turn==p.turn)
         end
         local function port(s,d)
          local x,y=0,3
          for i=1,s.turn do x,y=3-y,x end
          return x+s.x,y+s.y,(d+s.turn*4)%16
         end
         local x,y,d=port(t[1],8)
         local u,v,e=port(t[2],4)
         local step=({[0]={0,-1},[4]={1,0},[8]={0,1},[12]={-1,0}})[d]
         assert(d==e and u-x==2*step[1] and v-y==2*step[2])
        """)

    def test_direct_pair_requires_exclusive_balanced_flow_and_standard_arm(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
         prototypes={entity={machine={tile_width=3,tile_height=3,type='assembling-machine'},belt={belt_speed=.0625}}}
         local loader=false
         package.loaded.transfer={single_device=function()return 'arm',loader end}
         local plan=require('direct_solid').pairs_for
         local s={transfer_mode='auto',belt_in='belt',belt_out='belt'}
         local c={available={arm=true},inserters={'arm'}}
         local function row(name,item,product)
          return {name=name,base_time=1,factory={name='machine',count=.1},ingredients={{name=item,count=1}},products={{name=product,count=1}}}
         end
         local a,b=row('a','raw','part'),row('b','part','done')
         assert(plan({b,a},s,c)[2].b==b)
         a.ingredients[2]={name='second',count=1}
         assert(not next(plan({b,a},s,c)))
         s.worker_pack=true
         local pair=plan({b,a},s,c)[2]
         assert(pair.extra=='arm')
         local list={}
         local _,meta=require('direct_solid').build_pair(pair,s,1,0,list)
         assert(#meta.inputs==2 and meta.inputs[2].ingredient=='second')
         assert(#list==9 and list[5].position.x==5.5)
         assert(not next(plan({a,b,row('c','part','extra')},s,c)))
         a.ingredients[2]=nil;s.worker_pack=nil
         assert(not next(plan({a,b,row('c','part','extra')},s,c)))
         assert(not next(plan({a,b,row('c','raw','part')},s,c)))
         a.products[1].count=2
         assert(not next(plan({a,b},s,c)))
         a.products[1].count=1
         s.link_mode='independent'
         assert(not next(plan({a,b},s,c)))
         s.link_mode=nil
         loader=true
         assert(not next(plan({a,b},s,c)))
         loader=false
         c.inserters={}
         assert(not next(plan({a,b},s,c)))
         c.inserters={'arm'}
         b.factory.count=1.1
         assert(not next(plan({a,b},s,c)))
        """)

    def test_direct_rows_share_output_without_extra_input_branches(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
         prototypes={entity={machine={tile_width=3,tile_height=3},belt={belt_speed=.0625},split={belt_speed=.0625}}}
         package.loaded.transfer={single_device=function()return 'arm',false end}
         local build=require('direct_solid').build
         for _,count in ipairs({3,12,15,16,17}) do
          local r={name='recipe',ingredients={{name='a',count=1}},products={{name='b',count=1}}}
          local es={}
          local _,h,m=build(r,{transfer_mode='auto',belt_in='belt',belt_out='belt'},'machine',count,0,0,1,es,
           {splitters={'split'}},nil,function(_,_,_,_,_,id)return id end)
          local used,machines,arms={},0,0
          for _,e in ipairs(es)do
           local size=e.name=='machine' and 3 or 1
           if e.name=='machine' then machines=machines+1 elseif e.name=='arm' then arms=arms+1 end
           for x=1,size do for y=1,size do
            local k=(e.position.x-size/2+x)..','..(e.position.y-size/2+y)
            assert(not used[k]);used[k]=true
           end end
          end
          assert(machines==count and arms==2*count)
          if count==3 or count==15 then assert(m.single_bank)
          else assert(h<count*3 and m.product_out.x==6 and m.width==13) end
         end
        """)

    def test_translation_timeout_releases_completed_blueprint(self):
        from lupa.lua52 import LuaRuntime
        source=(release.ROOT/'control.lua').read_text(encoding='utf8')
        start=source.index('local function advance_generation()')
        end=source.index('script.on_event(defines.events.on_string_translated',start)
        LuaRuntime().execute("""
            local player={connected=true}
            local job={inventory={},description_started=100,description_request=42}
            storage={bfh_generation=job}
            game={tick=699,get_player=function()return player end}
            local delivered=0
            local function deliver_blueprint(owner,j)
                assert(owner==player and not j.description_request)
                delivered=delivered+1
                return true
            end
        """+source[start:end]+"""
            advance_generation();assert(delivered==0)
            player.connected=false;game.tick=700
            advance_generation();assert(delivered==0)
            player.connected=true
            advance_generation();advance_generation();assert(delivered==1)
        """)

    def test_planetary_auto_transport_excludes_only_orbital_logistics(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
         local m=require('automatic_belts')
         local items={}; prototypes={entity={}}
         for _,prefix in ipairs({'fast-','se-space-','se-deep-space-'}) do
          for _,kind in ipairs({'transport-belt','underground-belt','splitter'}) do
           local name=prefix..kind
           items[name]=name;prototypes.entity[name]={type=kind,belt_speed=prefix=='fast-' and .0625 or .125}
          end
         end
         for _,name in ipairs({'aai-fast-loader','aai-se-space-loader','kr-se-deep-space-loader-black'})do
          items[name]=name;prototypes.entity[name]={type='loader-1x1'}
         end
         items.factory='se-space-assembling-machine'
         prototypes.entity[items.factory]={type='assembling-machine'}
         local excluded={previous=true}
         local land=m.ground_catalog(items,excluded,{space=false})
         assert(land.factory and land['aai-fast-loader'] and excluded.previous)
         assert(excluded['kr-se-deep-space-loader-black'] and excluded['aai-se-space-loader'])
         local function belts(catalog)
          return m.available(catalog,{},nil,
           function(n)return (n:gsub('transport%-belt','underground-belt')) end,
           function(n)return (n:gsub('transport%-belt','splitter'))end)
         end
         local b=belts(land)
         assert(#b==1 and b[1]=='fast-transport-belt')
         assert(#belts(m.ground_catalog(items,{},{space=true}))==3)
         assert(items['se-space-transport-belt'] and not land['se-space-transport-belt'])
         local groups=require('capacity').split({factory={count=128},products={{name='copper-plate',count=80}},
           ingredients={{name='copper-ore',count=80}}},{belt_in=b[1],belt_out=b[1]})
         assert(groups==3)
         local fast,slow=b[1],'transport-belt'
         prototypes.entity[slow]={type=slow,belt_speed=.03125}
         local function line(names)
          local es={}
          for i,name in ipairs(names) do es[i]={name=name,position={x=i,y=1},direction=4} end
          m.match_stubs(es,{fast,slow});return es[2].name
         end
         assert(line{fast,slow}==fast and line{fast,slow,fast}==fast)
         assert(line{fast,slow,slow}==slow and line{slow,fast}==fast)
         local blocks={{recipe_node={ingredients={{type='fluid'},{type='item'}}}}}
         local search=require('layout_search')
         for tiers,gap in ipairs({2,3}) do
          local opts=search.fluid_first({{gap=2}},blocks,'ordinary','containers',tiers)
          assert(opts[1].gap==gap and opts[2].gap==6)
          assert((opts[1].compact_distribution==true)==(tiers==1) and not opts[2].compact_distribution)
         end
        """)

    def test_automatic_belts_report_user_exclusions_and_accept_restored_space_set(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
         prototypes={entity={belt={type='transport-belt',belt_speed=.125},ug={type='underground-belt',belt_speed=.125},split={type='splitter',belt_speed=.125},ground={type='transport-belt',belt_speed=.0625,collision_mask={layers={space=true}}}}}
         local m=require('automatic_belts');local items={a='belt',b='ug',c='split',d='ground'}
         local function ug()return 'ug'end;local function sp()return 'split'end
         local ctx={properties={},forbidden_layers={space=true}}
         assert(#m.available(items,{},ctx,ug,function()return nil end)==0)
         assert(#m.available(items,{},ctx,sp,ug)==0)
         prototypes.entity.split.type='container'
         assert(#m.available(items,{},ctx,ug,sp)==0)
         prototypes.entity.split.type='splitter'
         local belts,blocked=m.available(items,{belt=true,ug=true,split=true},ctx,ug,sp)
         assert(#belts==0 and #blocked==3)
         belts,blocked=m.available(items,{ug=true,split=true},ctx,ug,sp)
         assert(#belts==0 and #blocked==2,'Removing the belt alone must still explain its blocked companions')
         belts,blocked=m.available(items,{},ctx,ug,sp)
         assert(#belts==1 and belts[1]=='belt'and #blocked==0,'Restored space set must be usable immediately')
         items.c=nil;belts,blocked=m.available(items,{},ctx,ug,sp)
         assert(#belts==0 and #blocked==0,'Missing research must not be reported as a user exclusion')
        """)

    def test_fractional_fluid_producer_keeps_a_working_reserve_in_balanced_oil_chain(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
         defines={wire_connector_id={circuit_red=1},control_behavior={single_fluid_box={exclusive_mode={send_segment_contents=1}}}}
         prototypes={entity={plant={type='assembling-machine'},pipe={type='pipe'}},recipe={acid={products={{type='fluid',name='acid',amount=50}}}}}
         local recipe={name='acid',base_time=1,factory={count=.2},products={{type='fluid',name='acid',count=10,amount=50}}}
         local es={{entity_number=1,name='plant',recipe='acid',position={x=3.5,y=3.5}},{entity_number=2,name='pipe',position={x=.5,y=.5}}}
         local ports={{x=0,y=0,machine=1,kind='output',fluid='acid'}}
         local oil=require('oil_balance')
         assert(oil.control(es,ports,{}, {recipe})==1,'A fractional fluid producer must not consume surplus oil inputs merely to fill the whole pipe capacity')
         local c=es[1].control_behavior.circuit_condition
         assert(c.comparator=='<'and c.constant==300 and c.first_signal.name=='acid')
         assert(oil.control(es,ports,nil,{recipe})==0,'Unbalanced standalone fluid targets must remain unchanged')
        """)

    def test_fluid_display_labels_preserve_pipes_and_leave_inlet_access(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
         script={active_mods={DisplayPlatesForked='1.7.0'}}
         prototypes={entity={pipe={tile_width=1,tile_height=1,type='pipe'},['copper-display-small']={tile_width=1,tile_height=1,type='simple-entity-with-owner'}}}
         for _,mode in ipairs({'connected','legacy','derived'})do local independent=mode~='connected'
          local es={{entity_number=1,name='pipe',position={x=.5,y=.5}}}
          local inlet={x=0,y=0,name='water',type='fluid',direction=4}
          local blocks={{fluid_inputs={{x=0,y_top=0,y_bot=10,ingredient='water',dir=4}}}}
          local count,missing=require('display_plates').add(es,blocks,not independent and {inlet}or nil,{pipe='pipe'},function()error('Fluid label must not request a belt tunnel')end,function()end,mode=='derived'and {{x=0,y=0,fluid='water',kind='input',dir=4,block=1},{x=0,y=5,fluid='water',kind='input',dir=4,block=1}}or nil)
          assert(count==1 and missing==0 and #es==2)
          assert(es[1].name=='pipe'and es[1].position.x==.5 and es[1].position.y==.5 and inlet.x==0)
          assert(es[2].icon.type=='fluid'and es[2].icon.name=='water'and es[2].icon.quality==nil)
          assert(es[2].position.x==.5 and math.abs(es[2].position.y-.5)==1,'Label must be beside the inlet')
         end
        """)

    def test_normal_transport_quality_survives_hidden_quality_feature(self):
        from lupa.lua52 import LuaRuntime
        lua = LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("prototypes={quality={normal={hidden=true,level=0},uncommon={hidden=false,level=1},hidden={hidden=true,level=9}}}")
        quality = lua.eval("require('transport_quality')")
        locked = lua.eval("{is_quality_unlocked=function() return false end}")
        available = quality.available(locked)
        self.assertEqual([available[i] for i in range(1, len(available)+1)], ['normal'])
        unlocked = lua.eval("{is_quality_unlocked=function() return true end}")
        available = quality.available(unlocked)
        self.assertEqual([available[i] for i in range(1, len(available)+1)], ['normal','uncommon'])

    def test_fluid_replay_completes_without_recopying_finished_paths(self):
        from lupa.lua52 import LuaRuntime
        lua = LuaRuntime(unpack_returned_tuples=True)
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        ticks, entities = lua.execute(r"""

local work=require('generation_work');local fluids=require('fluids')
prototypes={entity={pipe={type='pipe',tile_width=1,tile_height=1,fluidbox_prototypes={}},box={tile_width=1,tile_height=1}}}
local base={entities={{entity_number=1,name='box',position={x=0.5,y=20.5}},{entity_number=2,name='box',position={x=70.5,y=20.5}}},ports={},padding={}}
for i=1,12 do base.ports[i]={x=(i-1)*5,y=0,dir=4,external=true,kind='input',fluid='water',block=i} end
for i=1,700 do base.padding[i]={a=i,b=i,c={x=i,y=i}} end
local cache={}
for tick=1,500 do
 work.begin(cache,64)
 local ok,out=pcall(function()
  work.resume_pending();work.replay()
  return work.cached('parent',function()
   local w=work.fork('input',base)
   local en,fail=fluids.route(w.entities,w.ports,3,{pipe='pipe'},function()end)
   assert(fail==0,'fluid routing failed')
   return {entities=w.entities,en=en}
  end,true)
 end)
 work.finish()
 if ok then return tick,#out.entities end
 assert(work.is_pending(out),tostring(out))
end
return false,cache.work_units

""")
        self.assertIsNot(ticks, False, "Fluid routing replay made no bounded progress")
        self.assertLessEqual(ticks, 500)
        self.assertEqual(entities, 58)

    def test_goal_index_matches_exhaustive_manhattan_distance(self):
        from lupa.lua52 import LuaRuntime
        import random
        lua = LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        goals = lua.eval("require('goal_distance')")
        rng = random.Random(124)
        for size in [1, 2, 10, 100, 500]:
            points = [(rng.randrange(-100,101), rng.randrange(-100,101)) for _ in range(size)]
            tree = goals.build(lua.table_from([lua.table_from(p) for p in points]))
            for _ in range(100):
                x,y = rng.randrange(-150,151),rng.randrange(-150,151)
                expected = min(abs(x-a)+abs(y-b) for a,b in points)
                self.assertEqual(goals.distance(tree,x,y),expected)

    def _fmf_runtime(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime(unpack_returned_tuples=True)
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
         prototypes={entity={}}
         local function proto(name,w,h,kind,connections)
          local cs={}
          for _,v in ipairs(connections)do
           local positions={};local x,y=v[2],v[3]
           for i=1,4 do positions[i]={x=x,y=y};x,y=-y,x end
           cs[#cs+1]={direction=v[1],positions=positions,connection_type='normal',connection_category={v[4]or'ducts'},flow_direction=v[5]or'input-output'}
          end
          prototypes.entity[name]={type=kind,tile_width=w,tile_height=h,fluidbox_prototypes={{pipe_connections=cs}}}
         end
         proto('pipe',1,1,'pipe',{{0,0,0,'default'},{4,0,0,'default'},{8,0,0,'default'},{12,0,0,'default'}})
         proto('duct',2,2,'storage-tank',{{0,0,-.5},{8,0,.5}})
         proto('duct-small',2,1,'storage-tank',{{0,0,-.25},{8,0,.25}})
         proto('duct-long',2,4,'storage-tank',{{0,0,-1.5},{8,0,1.5}})
         proto('duct-curve',2,2,'storage-tank',{{0,0,-.5},{12,-.5,0}})
         proto('duct-t-junction',2,2,'storage-tank',{{0,0,-.5},{4,.5,0},{12,-.5,0}})
         proto('duct-cross',2,2,'storage-tank',{{0,0,-.5},{4,.5,0},{8,0,.5},{12,-.5,0}})
         local default={{4,.5,-.5},{4,.5,.5},{8,.5,.5},{8,-.5,.5},{12,-.5,-.5},{12,-.5,.5}}
         local ins={{0,0,-.5,'ducts','output'}};for _,p in ipairs(default)do ins[#ins+1]={p[1],p[2],p[3],'default','input'}end
         proto('duct-intake',2,2,'pump',ins)
         local exhaust={{8,0,.5,'ducts','input'},{0,.5,-.5,'default','output'},{0,-.5,-.5,'default','output'},{4,.5,-.5,'default','output'},{4,.5,.5,'default','output'},{12,-.5,-.5,'default','output'},{12,-.5,.5,'default','output'}}
         proto('duct-exhaust',2,2,'pump',exhaust)
         proto('pump',1,2,'pump',{{0,0,-.5,'default','output'},{8,0,.5,'default','input'}})
         catalog={pipe='pipe',underground='ug',distance=10,limit=3000,pump_capacity=1200,ordinary_extent=320,
          junctions={['duct-curve']={0,12},['duct-t-junction']={0,4,12},['duct-cross']={0,4,8,12}}}
        """)
        return lua

    def test_fmf_does_not_cosmetically_replace_a_sufficient_native_pipeline(self):
        lua=self._fmf_runtime()
        lua.execute("""
         local es={};for x=0,100 do es[#es+1]={entity_number=#es+1,name='pipe',position={x=x+.5,y=.5}}end
         local result,id,status=require('fmf').promote(es,{},102,{},catalog)
         assert(result==es and id==102 and status.not_required and status.bridges==0)
        """)

    def test_long_native_pipeline_prefers_a_pump_and_uses_fmf_for_higher_flow(self):
        for rate in (500,2000):
            lua=self._fmf_runtime();lua.globals().test_rate=rate
            lua.execute("""
             local es={};for x=0,500 do es[#es+1]={entity_number=#es+1,name='pipe',position={x=x+.5,y=.5}}end
             local ps={{x=0,y=0,dir=4,kind='output',fluid='water',rate=test_rate},{x=500,y=0,dir=12,kind='input',fluid='water',rate=test_rate}}
             local result,id,status=require('fmf').promote(es,ps,502,{},catalog)
             assert((test_rate==500 and status.pumps==1 and status.bridges==0)or(test_rate==2000 and status.bridges==1))
             assert(#require('fluid_graph').check(result,ps)==0)
            """)

    def test_fmf_rejects_unresolved_extent_and_keeps_separate_small_networks(self):
        lua=self._fmf_runtime()
        lua.execute("""
         local es={};for x=0,500 do es[#es+1]={entity_number=#es+1,name='pipe',position={x=x+.5,y=.5}}end
         local ps={{x=0,y=0,dir=4,kind='output',fluid='water',rate=4000},{x=500,y=0,dir=12,kind='input',fluid='water',rate=4000}}
         local result,id,status=require('fmf').promote(es,ps,502,{},catalog)
         assert(status.skipped.extent==1 and status.bridges==0 and status.pumps==0)
         es={};for _,start in ipairs({0,500})do for x=start,start+20 do es[#es+1]={entity_number=#es+1,name='pipe',position={x=x+.5,y=.5}}end end
         result,id,status=require('fmf').promote(es,{},43,{},catalog)
         assert(not status.skipped.extent and status.bridges==0 and status.pumps==0 and #result==#es)
        """)

    def test_fmf_internal_branch_uses_native_junctions_in_every_rotation(self):
        lua=self._fmf_runtime()
        lua.execute("""
         local source={{name='duct',position={x=0,y=0},direction=8},{name='duct-small',position={x=0,y=1.5},direction=8},
          {name='duct-exhaust',position={x=0,y=3},direction=8},{name='duct-intake',position={x=0,y=6},direction=8},
          {name='duct-long',position={x=0,y=9},direction=8},{name='pipe',position={x=.5,y=4.5}},
          {name='pipe',position={x=1.5,y=4.5}},{name='pipe',position={x=2.5,y=4.5}},
          {name='duct-intake',position={x=3,y=6},direction=8},{name='duct-long',position={x=3,y=9},direction=8}}
         local work=require('generation_work');local orientation=require('orientation')
         for turn=0,3 do local es=work.copy(source);for i,e in ipairs(es)do e.entity_number=i;orientation.entity(e,turn)end
          local result,id,status=require('fmf_topology').coalesce(es,{},11,catalog)
          assert(status.junctions==1 and status.transitions_removed==3)
          local junctions=0
          for _,e in ipairs(result)do
           assert(e.name~='pipe'and e.name~='duct-intake'and e.name~='duct-exhaust','Internal FMF branch must stay in the duct network')
           if e.name=='duct-t-junction'then junctions=junctions+1 end
          end
          assert(junctions==1 and #require('fluid_graph').check(result,{})==0)
         end
        """)

    def test_bridge_poles_cannot_overlap_uncommitted_ancestor_poles(self):
        from lupa.lua52 import LuaRuntime
        source=(release.ROOT / "power.lua").read_text(encoding="utf8")
        start=source.index("     local function offer(x,y)")
        end=source.index("     local dx,dy=b.tx-n.x",start)
        LuaRuntime().execute("""
          local function key(x,y)return x..','..y end
          local p={w=2,h=2,wire=18}
          local n={x=0,y=0,cost=0}
          local b={tx=15,ty=0,cost={},parents={['0,0']={x=-3,y=-3}},heap={}}
          local s={xmin=-30,xmax=30,ymin=-30,ymax=30}
          local function free()return true end
          local accepted={}
          local function push(_,value)accepted[#accepted+1]=value end
        """+source[start:end]+"""
          offer(1,0)   -- overlaps the current, not-yet-built 2x2 pole
          offer(-3,-2) -- overlaps another pole in the candidate bridge
          offer(2,0)   -- touching footprints are allowed
          assert(#accepted==1 and accepted[1].x==2)
        """)

    def test_consumer_load_rounds_rows_but_not_rare_batches(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
         local m=require('production_reserve')
         local function row(name,count,rate,ingredient,usage)
          return {base_time=60,factory={count=count},products={{name=name,count=rate}},
           ingredients=ingredient and {{name=ingredient,count=usage}} or {}}
         end
         local glass=row('glass',2.5,75,'sand',150)
         local a=row('a',1.25,5,'glass',50)
         local b=row('b',2.5,5,'glass',25)
         local sand=row('sand',3,150)
         local rs=m.apply({glass,a,sand,b},'consumers')
         assert(rs[1].factory.count==4 and rs[3].factory.count==5)
         assert(rs[2].factory.count==2 and rs[4].factory.count==3)
         assert(glass.factory.count==2.5 and glass.ingredients[1].count==150)
         local sat=row('sat',1/240,.0375,'part',3.75)
         local part=row('part',.5,3.75)
         local science=row('science',40/3,60,'sat',.0375)
         rs=m.apply({part,sat,science},'consumers')
         assert(math.abs(rs[2].products[1].count-.04)<1e-8)
         assert(math.abs(rs[1].products[1].count-4)<1e-8 and rs[3].factory.count==14)
         rs=m.apply({row('a',2.2,5,'b',5),row('b',2.1,5,'a',5)},'consumers')
         assert(rs[1].factory.count==2.2 and rs[2].factory.count==2.1)
        """)

    def test_edge_slide_stops_before_turning_space(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        source=(release.ROOT/"layout.lua").read_text(encoding="utf8")
        lua.globals().slide=lua.execute(source.rsplit("return M",1)[0]+"return shorten_links")
        lua.execute("""
         for _,axis in ipairs({'x','y'})do
          local function point(d)
           return {x=axis=='x' and d or .5,y=axis=='y' and d or .5}
          end
          local r,g={},{}
          for i,d in ipairs({0,20})do
           local p=point(d)
           r[i]={x=math.floor(p.x),y=math.floor(p.y),w=4,h=4,turn=0}
           g[i]={[0]={stubs={},output=point(3.5),inputs={point(.5)}}}
          end
          g[2][0].stubs={point(-4.5)}
          slide(r,g,{{source=1,target=2,input=1}},2)
          assert(r[2][axis]-r[1][axis]==18)
          for i=1,10 do slide(r,g,{{source=1,target=2,input=1}},2) end
          assert(r[2][axis]-r[1][axis]==9)
          assert(r[1][axis]%1==0 and r[2][axis]%1==0)
         end
        """)

    def test_warehouse_preserves_aisles_and_external_ports(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        source=(release.ROOT/"layout.lua").read_text(encoding="utf8")
        lua.globals().slide=lua.execute(source.rsplit("return M",1)[0]+"return shorten_links")
        lua.execute("""
          local r,g={},{}
          for i,x in ipairs({0,10,18,40}) do
            r[i]={x=x,y=0,w=4,h=4,turn=0}
            g[i]={[0]={stubs={},output={x=3.5,y=.5},inputs={{x=.5,y=.5}}}}
          end
          local b={{},{pool_container=true},{},{}}
          local wires={{source=1,target=2,input=1},{source=2,target=3,input=1},{source=2,target=4,input=1}}
          local edge={raw={{},{},{},{}},terminal={},terminal_ports={{},{1},{},{}}}
          slide(r,g,wires,3,true,b,edge)
          assert(r[2].x==10)
          edge.terminal_ports[2]={}
          g[3][0].stubs={{x=-3.5,y=.5}}
          slide(r,g,wires,3,true,b,edge)
          assert(r[2].x==10)
          g[3][0].stubs={}
          slide(r,g,wires,3,true,b,edge)
          assert(r[2].x==11 and r[3].x==18 and r[4].x==40)
        """)

    def test_internal_group_closes_gap_without_blocking_a_turn(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        source=(release.ROOT/"layout.lua").read_text(encoding="utf8")
        lua.globals().slide=lua.execute(source.rsplit("return M",1)[0]+"return shorten_links")
        lua.execute("""
          local r,g={},{}
          for i,x in ipairs({0,10,20,30}) do
            r[i]={x=x,y=0,w=4,h=4,turn=0}
            g[i]={[0]={stubs={},output={x=3.5,y=.5},inputs={{x=.5,y=.5}}}}
          end
          g[2][0].corridors={{l=4,r=8,t=0,b=4}}
          local wires={{source=2,target=3,input=1},{source=2,target=3,input=1}}
          for _=1,3 do slide(r,g,wires,0,true) end
          assert(r[2].x==11 and r[3].x==19)
          assert(r[1].x==0 and r[4].x==30)
          r[2].x=10
          wires[1].weight=3
          wires[2]={source=1,target=2,input=1}
          slide(r,g,wires,0,true)
          assert(r[2].x==10,'moving closer to one peer would lengthen another link')
        """)

    def test_row_compaction_carries_neighbours_and_preserves_approaches(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        source=(release.ROOT / "layout.lua").read_text(encoding="utf8")
        lua.globals().compact=lua.execute(source.rsplit("return M",1)[0]+"return compact_rows")
        lua.execute("""
         local function run(middle,stub,output)
          local rs,g={},{}
          for i,y in ipairs({0,middle,20}) do
           rs[i]={x=0,y=y,w=4,h=4,turn=0}
           g[i]={[0]={stubs={},output={x=1,y=output or 0},inputs={{x=1,y=0}}}}
          end
          if stub then g[2][0].stubs={{x=1.5,y=stub}} end
          compact(rs,g,{{source=1,target=3,input=1}},2)
          assert(rs[1].y==0 and rs[2].y>=6 and rs[3].y-rs[2].y>=6)
          return rs[2].y,rs[3].y
         end
         local b,c=run(13)
         assert(b==11 and c==17,'Move the neighbour with the outer row')
         b,c=run(12)
         assert(b==12 and c==18,'Do not start a new group for one extra tile')
         b,c=run(11,7.5)
         assert(b==9 and c==17 and b+7.5<c,'The approach must remain free')
         b,c=run(13,nil,24)
         assert(b==13 and c==20,'Reject moves that lengthen the connection')
        """)

    def test_pool_exchange_preserves_footprints_and_guards(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        source=(release.ROOT / "layout.lua").read_text(encoding="utf8")
        lua.globals().exchange=lua.execute(source.rsplit("return M",1)[0]+"return exchange")
        lua.execute("""
         local rects={{x=0,y=0,w=5,h=7,turn=0},{x=40,y=0,w=7,h=5,turn=0},
                      {x=50,y=0,w=1,h=1,turn=0},{x=-4,y=0,w=1,h=1,turn=0}}
         local blocks={{pool_container=true},{pool_container=true},{},{}}
         local geometry={}
         for i=1,4 do
          geometry[i]={}
          for n=0,3 do
           geometry[i][n]={stubs={},output={x=0,y=0},inputs={{x=0,y=0}}}
          end
         end
         local wires={{source=1,target=3,input=1},{source=2,target=4,input=1}}
         local boundary={raw={{},{},{},{}},terminal={},terminal_ports={{1},{},{},{}}}
         assert(not exchange(rects,blocks,geometry,wires,boundary))
         boundary.terminal_ports[1]={}
         for _,n in ipairs({1,3}) do geometry[1][n].stubs={{x=10,y=0}} end
         assert(not exchange(rects,blocks,geometry,wires,boundary))
         assert(rects[1].x==0 and rects[1].turn==0 and rects[1].w==5)
         geometry[1][3].stubs={}
         assert(exchange(rects,blocks,geometry,wires,boundary))
         assert(rects[1].x==40 and rects[1].turn==3 and rects[1].w==7 and rects[1].h==5)
         assert(rects[2].x==0 and rects[2].w==5 and rects[2].h==7)
         assert(not exchange(rects,blocks,geometry,wires,boundary))
        """)

    def test_layout_point_buckets_preserve_exact_overlap_counts(self):
        import random
        from lupa.lua52 import LuaRuntime
        lua = LuaRuntime(unpack_returned_tuples=True)
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        source = (release.ROOT / "layout.lua").read_text(encoding="utf8")
        helpers = lua.execute(source.rsplit("return M", 1)[0] + "return {bucket=bucket, count=point_count}")
        rng = random.Random(133)
        points = [(rng.randrange(-100, 101) + .5, rng.randrange(-100, 101) + .5) for _ in range(2000)]
        points += points[:100]  # Repeated approach points still count separately.
        index = lua.table()
        for x, y in points:
            cell = helpers.bucket(index, x // 8, y // 8)
            cell[len(cell) + 1] = lua.table_from({"x": x, "y": y})
        for _ in range(300):
            x, y = rng.randrange(-120, 120), rng.randrange(-120, 120)
            w, h = rng.randrange(1, 80), rng.randrange(1, 80)
            expected = sum(x <= px < x + w and y <= py < y + h for px, py in points)
            self.assertEqual(helpers.count(index, lua.table_from({"x": x, "y": y, "w": w, "h": h})), expected)

    def test_completed_prefix_replay_is_bounded_and_mutable_results_stay_isolated(self):
        from lupa.lua52 import LuaRuntime
        lua = LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        ticks = lua.execute(r"""

local work=require('generation_work')
local data={values={}};for i=1,500 do data.values[i]=i end
work.register('test-result',function(args) return true,work.copy(args.data) end)
local cache={}
for tick=1,64 do
 work.begin(cache,64)
 local ok,value=pcall(function()
  work.resume_pending()
  return work.cached('parent',function()
   local values={}
   for i=1,8 do
    local value=work.operation('test-result',nil,{data=data})
    assert(value.values[1]==1,'mutable result leaked into cached snapshot')
    value.values[1]=-i;values[i]=value
   end
   return values
  end,true)
 end)
 work.finish()
 if ok then for i,v in ipairs(value) do assert(v.values[1]==-i) end;return tick end
 assert(work.is_pending(value),tostring(value))
 if tick%10==0 then cache=work.copy(cache) end
end
return false

""")
        self.assertIsNot(ticks,False,"Completed prefix replay repeated restoration instead of advancing")
        self.assertLessEqual(ticks,64)

    def test_pipe_interval_index_matches_exhaustive_overlap_checks(self):
        from lupa.lua52 import LuaRuntime
        import random
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        intervals=lua.eval("require('pipe_intervals')")
        rng=random.Random(124)
        tunnels=[]
        for _ in range(300):
            x,y=rng.randrange(-20,21),rng.randrange(-20,21)
            dx,dy=rng.randrange(-10,11),0
            if rng.randrange(2): dx,dy=dy,dx
            tunnels.append(dict(x=x,y=y,xx=x+dx,yy=y+dy))
        index=intervals.build(lua.table_from(tunnels,recursive=True))
        for _ in range(1000):
            x,y=rng.randrange(-30,31),rng.randrange(-30,31)
            dx,dy=rng.randrange(-15,16),0
            if rng.randrange(2):dx,dy=dy,dx
            xx,yy=x+dx,y+dy
            expected=not any((x==xx and t['x']==t['xx'] and x==t['x'] and max(min(y,yy),min(t['y'],t['yy']))<=min(max(y,yy),max(t['y'],t['yy']))) or
                (y==yy and t['y']==t['yy'] and y==t['y'] and max(min(x,xx),min(t['x'],t['xx']))<=min(max(x,xx),max(t['x'],t['xx']))) for t in tunnels)
            self.assertEqual(intervals.clear(index,x,y,xx,yy),expected)

    def test_long_handed_capacity_is_positive_without_joining_one_tile_catalog(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime(unpack_returned_tuples=True)
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        rate=lua.execute("""
         prototypes={entity={belt={belt_speed=.03125},arm={type='inserter',
          inserter_pickup_position={x=0,y=-2},inserter_drop_position={x=0,y=2.2},
          get_inserter_rotation_speed=function()return .02 end,
          get_inserter_extension_speed=function()return .0457 end}},item={iron={stack_size=100}}}
         return require('transfer').rate('arm',{},'belt',{'iron'},'input')
        """)
        self.assertGreater(rate,0)
        self.assertLessEqual(rate,1.2)

    def test_section_transitions_use_remaining_budget_without_idle_ticks(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime(unpack_returned_tuples=True)
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        ticks,total=lua.execute("""
         local work=require('generation_work');local cache={}
         for tick=1,50 do
          work.begin(cache,18000)
          local ok,value=pcall(function()
           work.resume_pending()
           local sum=0
           for i=1,100 do work.section_boundary();sum=sum+i end
           return sum
          end)
          work.finish()
          if ok then return tick,value end
          assert(work.is_pending(value),tostring(value))
          cache=work.copy(cache)
         end
         error('Section transitions did not complete within the tick budget')
        """)
        self.assertEqual(total,5050)
        self.assertLessEqual(ticks,8)

    def test_fast_belt_retry_requires_a_transport_upgrade(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={yellow={belt_speed=.03125},red={belt_speed=.0625}}}
         local capacity=require('capacity')
         local choice={input='yellow',output='red',fastest='red'}
         local issues={'Disconnected fluid network: water',rate_limits={}}
         assert(not capacity.retry_belts(choice,issues))
         issues.rate_limits[1]='input transfer deficit'
         assert(capacity.retry_belts(choice,issues))
         issues.rate_limits={};choice.output='yellow'
         assert(capacity.retry_belts(choice,issues))
         choice.input='red';choice.output='red'
         assert(not capacity.retry_belts(choice,issues))
         choice.belts={'yellow','red'};issues.belt_failures=1
         assert(capacity.retry_belts(choice,issues),'A local slow branch may need a longer underground tier')
         choice.belts={'red'};assert(not capacity.retry_belts(choice,issues),'Do not repeat a fastest-only pass')
        """)

    def test_foreign_underground_pipe_blocks_only_its_surface_opening(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime(unpack_returned_tuples=True)
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        away,facing,ordinary=lua.execute("""
         local work=require('generation_work');local handlers={};local register=work.register
         work.register=function(label,fn)handlers[label]=fn;register(label,fn)end
         require('fluids')
         local args={p={x=0,y=0,dir=4,group='water'},targets={['2,0']=true},occupied={},
          network={['1,1']={group='oil',dir=8}},reserved={['1,1']='oil'},tunnels={},external_access={},
          xmin=0,xmax=2,ymin=0,ymax=0,maxdist=0}
         local function length()
          local done,path=handlers['fluid-search'](args,{})
          assert(done and path);return #path
         end
         local away=length()
         args.network['1,1'].dir=0;local facing=length()
         args.network['1,1'].dir=nil;local ordinary=length()
         return away,facing,ordinary
        """)
        self.assertEqual(away,2)
        self.assertGreater(facing,2)
        self.assertGreater(ordinary,2)

    def test_fluid_first_candidate_uses_recipe_data_before_placement(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local search=require('layout_search')
         local options={{gap=0,arrays={pack=true}},{gap=2,dense=true}}
         local blocks={{recipe_node={ingredients={{type='fluid',name='water'},{type='item',name='coal'}}}}}
         local result=search.fluid_first(options,blocks,'normal')
         assert(#result==4 and result[1].fluids_first and result[1].gap==2)
         assert(result[2].fluids_first and result[2].gap==4)
         assert(result[3]==options[1] and result[4]==options[2])
         assert(not options[1].fluids_first)
         assert(search.fluid_first(options,blocks,'thorough')==options)
         for i=2,40 do blocks[i]=blocks[1] end
         local staged=search.fluid_first(options,blocks,'normal','belts')
         assert(staged[1].inputs_first and not staged[2].inputs_first)
         assert(staged[1].gap==staged[2].gap and staged[1].fluids_first)
         assert(not search.fluid_first(options,blocks,'normal','containers')[1].inputs_first)
         local containers=search.fluid_first(options,blocks,'normal','containers')
         assert(containers[1].gap==2 and containers[2].gap==6)
         assert(search.fluid_first(options,{},'normal')==options)
         local pure=search.fluid_first(options,{{recipe_node={ingredients={{type='fluid',name='water'}}}}},'normal')
         assert(pure[1].fluid_compact and pure[1].gap==0 and pure[1].align_ports and pure[1].flow_aware)
         assert(pure[2].gap==2 and not pure[2].fluid_compact,'Keep the proven clearance fallback')
        """)

    def test_underground_route_can_cross_a_foreign_surface_pipe(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime(unpack_returned_tuples=True)
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local work=require('generation_work');local handlers={};local register=work.register
         work.register=function(label,fn)handlers[label]=fn;register(label,fn)end
         require('fluids')
         local args={p={x=0,y=0,dir=4,group='water'},targets={['4,0']=true},occupied={},
          network={['2,0']={group='oil'}},reserved={['2,0']='oil'},tunnels={},external_access={},
          xmin=0,xmax=4,ymin=0,ymax=0,maxdist=2}
         local done,path=handlers['fluid-search'](args,{})
         assert(done and path and #path==1)
         assert(path[1].ax==1 and path[1].bx==3 and path[1].dir==4)
        """)

    def test_blocked_belt_target_rejects_before_directional_search(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime(unpack_returned_tuples=True)
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        plan,reason=lua.execute("""
         local routing=require('routing')
         return routing.plan{sx=0,sy=0,tx=5,ty=5,start_dir=4,final_dir=4,target_free=true,max_distance=0,
          occupied=function(x,y)if (x==4 and y==5) or (x==5 and (y==4 or y==6)) then return 'machine' end end,
          cell=function()end,margin=10}
        """)
        self.assertIsNone(plan)
        self.assertEqual(reason,'blocked-target-approach')

    def test_merged_outlet_keeps_surface_belt_before_tunnel(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
         local routing=require('routing')
         local c={occupied={['2,0']='machine'},endpoint_reservations={},reserved_taps={},
          cell_kind={['0,0']='belt',['0,1']='belt',['-1,0']='belt'},cell_dir={['0,0']=4,['0,1']=0,['-1,0']=4},
          block_cells={['0,0']=1,['0,1']=1,['-1,0']=1},machine_cells={},port_access={},source_owner=1,target_owner=2}
         local args={sx=0,sy=0,tx=6,ty=0,start_dir=4,final_dir=4,target_free=true,start_tunnel=true,
          max_distance=6,context=c,min_y=0,max_y=0,min_x=0,max_x=6,margin=0,avoid_empty_tunnels=true}
         local plan=assert(routing.plan(args),'Keep the merged outlet and start the tunnel one tile later')
         assert(plan[1].x==0 and plan[1].kind=='belt')
         local input;for _,p in ipairs(plan)do if p.kind=='ug_in'then input=p end end
         assert(input and input.x==1,'A side-fed outlet must not become an underground entrance')
         c.occupied['1,0']='machine'
         assert(not routing.plan(args),'Reject a boxed-in merge instead of discarding its side-fed lane')
        """)

    def test_own_block_tunnel_does_not_allow_foreign_transit(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime(unpack_returned_tuples=True)
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local routing=require('routing')
         local c={occupied={['2,0']='machine',['3,0']='machine'},endpoint_reservations={},
          reserved_taps={},cell_kind={},cell_dir={},block_cells={},machine_cells={},port_access={},
          source_owner=1,target_owner=2}
         for x=0,4 do c.block_cells[x..',0']=1 end
         c.machine_cells['2,0']=true;c.machine_cells['3,0']=true
         local args={sx=0,sy=0,tx=6,ty=0,start_dir=4,final_dir=4,target_free=true,
          start_tunnel=true,max_distance=5,context=c,min_y=0,max_y=0,min_x=0,max_x=6,
          margin=0,avoid_empty_tunnels=true}
         local plan=assert(routing.plan(args),'Own ingredient/output tunnel must remain legal')
         local tunnels=0;for _,p in ipairs(plan) do if p.kind=='ug_in' then tunnels=tunnels+1 end end
         assert(tunnels==1)
         c.block_cells['2,0']=3;c.block_cells['3,0']=3
         assert(not routing.plan(args),'Foreign production block must not become a transit corridor')
        """)

    def test_belt_route_avoids_a_tunnel_with_equal_length_and_turns(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime(unpack_returned_tuples=True)
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local c={occupied={},endpoint_reservations={},reserved_taps={},cell_kind={},cell_dir={}}
         for _,k in ipairs({'2,4','1,3','4,0','6,3','8,0','9,0'}) do c.occupied[k]='machine' end
         local plan=assert(require('routing').plan{sx=0,sy=0,tx=10,ty=3,start_dir=4,final_dir=8,
          target_free=true,start_tunnel=true,max_distance=4,context=c,min_y=-1,max_y=5,
          min_x=0,max_x=10,margin=3,avoid_empty_tunnels=true})
         local turns,d=0,4
         for _,p in ipairs(plan) do
          assert(p.kind=='belt')
          if p.d~=d then turns=turns+1;d=p.d end
         end
         assert(#plan==14 and turns==3 and d==8)
        """)

    def test_existing_underground_belts_keep_their_own_tier(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime(unpack_returned_tuples=True)
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local routing=require('routing')
         local c={occupied={['2,0']='belt',['4,0']='belt'},endpoint_reservations={},reserved_taps={},
          cell_kind={['2,0']='ug_in',['4,0']='ug_out'},cell_dir={['2,0']=4,['4,0']=4},
          ug_name='red',ug_names={['2,0']='yellow',['4,0']='yellow'}}
         local plan=assert(routing.plan{sx=0,sy=0,tx=7,ty=0,start_dir=4,final_dir=4,
          target_free=true,max_distance=5,ug_name='red',context=c,min_y=0,max_y=0,
          min_x=0,max_x=7,margin=0,avoid_empty_tunnels=true})
         local paired=false
         for i,p in ipairs(plan) do
          if p.kind=='ug_in' and p.x==1 and plan[i+1].x==6 then paired=true end
         end
         assert(paired,'Different underground tiers may cross without stealing a pair')
        """)

    def test_container_exports_preserve_terminal_slot_identity(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={belt={tile_width=1,tile_height=1}}}
         package.loaded.capacity={belt=function()return 15 end}
         package.loaded.container_distribution={
          context=function()return {capacity=15}end,
          select=function()return {w=3,h=3}end,
          emit=function(es,id,c,s,ni,no,x,y,name)
           local inputs,outputs={},{}
           for i=1,ni do inputs[i]={x=x,y=y+i,direction=4};outputs[i]={x=x+4,y=y+i,direction=4}end
           return inputs,outputs,9,id
          end}
         local outputs,consumers=require('output_flows').plan(
          {{name='belt',position={x=.5,y=.5}}},{{name='iron-plate',type='item',rate=20}},
          {belt_out='belt',distribution_mode='containers',input_side=12,output_side=4},1,{})
         assert(#outputs==2 and #consumers==2)
         for i,p in ipairs(outputs) do assert(p.export_slot==i and consumers[i].export==p)end
        """)

    def test_collector_aligns_at_both_edges_without_unused_side_space(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={belt={tile_width=1,tile_height=1}}}
         package.loaded.capacity={belt=function()return 15 end,flow=function()return 1 end}
         package.loaded.resources={ports=function(b)return {b.product_out} end}
         package.loaded.container_distribution={
          context=function()return {capacity=15} end,
          select=function()return {w=2,h=2} end,
          emit=function(es,id,c,s,ni,no,x,y)
           return {{x=x-7,y=y+3,direction=4}},{{x=x-1,y=y+3,direction=4}},8,id
          end}
         for _,row in ipairs({0,18}) do
          local outputs,consumers=require('output_flows').plan(
           {{name='belt',position={x=.5,y=.5}},{name='belt',position={x=.5,y=19.5}}},
           {{name='gear',type='item',rate=1}},
           {belt_out='belt',distribution_mode='containers',input_side=12,output_side=4},3,
           {{product_out={x=0,y=row},recipe_node={products={{name='gear'}}}}})
          assert(outputs[1].y==row and consumers[1].inputs[1].y==row)
          assert(consumers[1].inputs[1].x==2)
         end
        """)

    def test_power_index_and_incremental_network_match_original_wiring(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
        local limit,step
        package.loaded.generation_work={register=function(k,f)step=f end,consume=function(n)limit=limit-n;return limit>=0 end}
        package.loaded.equipment={}
        defines={wire_connector_id={pole_copper=5}}
        prototypes={entity={a={tile_width=3,tile_height=2,electric_energy_source_prototype={}}}}
        local function run(budget)
         local a={entities={},pole={wire=6,radius=2.5,w=1,h=1,name='pole'},access={}}
         for i,v in ipairs({{-18,-8},{-12,-8},{-5,-8},{4,4},{21,7},{21,-8},{5,10},{26,6}}) do
          a.entities[i]={name='a',entity_number=i,position={x=v[1]+.5,y=v[2]},direction=i%2*4}
         end
         local s={}
         for tick=1,10000 do
          limit=budget
          local done,p,status=step(a,s)
          if done then
           local parts={status.components,status.uncovered}
           for _,e in ipairs(p)do parts[#parts+1]=math.floor(e.position.x)..','..math.floor(e.position.y) end
           for _,v in ipairs(s.edges)do parts[#parts+1]=v[1]..'-'..v[2] end
           return table.concat(parts,';')
          end
         end
         error('stalled')
        end
        require('power')
        local reference='1;0;4,6;23,3;-15,-6;-2,-5;18,-6;20,-2;4,1;0,-3;-10,-6;-5,-5;13,-6;9,-3;5,0;2-6;6-5;1-7;7-8;8-4;3-9;9-10;10-4;5-11;11-12;12-13;13-7'
        assert(run(10000000)==reference)
        assert(run(32)==reference)
        """)

    def test_power_prunes_only_duplicate_coverage_before_wiring(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local step
         package.loaded.generation_work={register=function(k,f)step=f end,consume=function()return true end}
         package.loaded.equipment={}
         defines={wire_connector_id={pole_copper=5}}
         require('power')
         local function run(coverage,n)
          local s={phase='choose',remaining=0,candidates={},demands={{},{}},covered={true,true},
           coverage=coverage,poles={},degree={},edges={},occupied={}}
          for j=1,3 do s.poles[j]={position={x=j+.5,y=.5},entity_number=j} end
          local done,poles,status=step({pole={wire=9,w=1,h=1}},s)
          assert(done and #poles==n and status.uncovered==0 and status.components==1)
          if n==2 then assert(poles[1].entity_number==1 and poles[2].entity_number==2) end
         end
         run({{1},{2},{1}},2)
         run(nil,3)
        """)

    def test_four_sided_internal_warehouse(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={loader={filter_count=0},belt={belt_speed=.0625}}}
         local m=require('container_distribution')
         local c={internal=true,selected='auto',loader='loader',containers={{name='box',w=6,h=6}}}
         for inputs=7,17 do for outputs=7,17 do
          assert((m.select(c,inputs,outputs)~=nil)==(inputs+outputs<=24))
          if inputs+outputs<=24 then
           local es,seen={},{}
           local a,b,h=m.emit(es,1,c,{belt_in='belt'},inputs,outputs,11,0,'sand')
           assert(#a==inputs and #b==outputs and h==12)
           for _,e in ipairs(es) do
            local k=e.position.x..','..e.position.y
            assert(not seen[k] and e.position.y>=0 and e.position.y<h)
            seen[k]=true
           end
          end
         end end
         c.selected='other';assert(not m.select(c,12,9))
         local edge={ordered_outlets=true,selected='auto',loader='loader',containers={{name='box',w=4,h=4}}}
         local _,ports=m.emit({},1,edge,{belt_in='belt'},2,8,11,0,'stone')
         for i,p in ipairs(ports) do assert(p.direction==(i<=4 and 0 or 4)) end
         assert(#ports==8)
        """)

    def test_internal_container_pools_all_producers_and_consumers(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={belt={tile_width=1,tile_height=1,type='transport-belt',belt_speed=.03125},
          split={tile_width=2,tile_height=1,type='splitter',belt_speed=.03125},
          loader={tile_width=1,tile_height=1,type='loader-1x1',filter_count=0},
          box={tile_width=3,tile_height=3,type='container'}}}
         local hubs=require('container_distribution')
         hubs.context=function()return {loader='loader',containers={{name='box',w=3,h=3,slots=48}},selected='auto'}end
         local es,bs={},{}
         for i=1,5 do
          es[i]={entity_number=i,name='belt',position={x=.5,y=i*10+.5},direction=4}
          bs[i]={entity_first=i,entity_last=i,offset_y=i*10,height=1,width=1,
           recipe_node={name='recipe'..i,base_time=1,ingredients={},products={}}}
          if i<=2 then
           bs[i].recipe_node.products={{name='iron',type='item',count=6}}
           bs[i].output_ports={{x=0,y=i*10,direction=4}}
          else
           bs[i].recipe_node.ingredients={{name='iron',type='item',count=3}}
           bs[i].inputs={{x=0,y=i*10,direction=4,ingredient='iron'}}
          end
         end
         local id,n=require('junction_plan').apply(es,bs,{belt_in='belt',belt_out='belt',distribution_mode='containers'},6,
          {{name='iron',type='item',rate=3}},{splitters={}})
         assert(n==1 and #bs==6)
         local pool=bs[6];assert(#pool.inputs==2 and #pool.output_ports==4)
         local boxes,loaders=0,0
         for _,e in ipairs(es)do
          if e.name=='box'then boxes=boxes+1;assert(e.bar==nil,'A distribution pool must retain its inventory capacity')end
          if e.name=='loader'then loaders=loaders+1 end
          assert(not e.output_priority and not e.input_priority)
         end
         assert(boxes==1 and loaders==6)
         for i=1,2 do assert(bs[i].output_ports[1].flow_edge==pool.inputs[i].flow_edge)end
         for i=3,5 do assert(bs[i].inputs[1].flow_edge==pool.output_ports[i-2].flow_edge)end
         assert(pool.output_ports[4].graph_terminal and pool.output_ports[4].terminal_slot==1)
         local share=0;for _,p in ipairs(pool.output_ports)do share=share+p.share end;assert(math.abs(share-1)<1e-9)
         local direct_es={{entity_number=1,name='belt',position={x=.5,y=.5},direction=4},
          {entity_number=2,name='belt',position={x=4.5,y=.5},direction=4}}
         local direct_bs={
          {entity_first=1,entity_last=1,recipe_node={base_time=1,products={{name='iron',count=6}},ingredients={}},output_ports={{x=0,y=0,direction=4}}},
          {entity_first=2,entity_last=2,recipe_node={base_time=1,products={},ingredients={{name='iron',count=6}}},inputs={{x=4,y=0,direction=4,ingredient='iron'}}}}
         require('junction_plan').apply(direct_es,direct_bs,{belt_in='belt',belt_out='belt',distribution_mode='containers'},3,{}, {splitters={'split'}})
         assert(#direct_bs==2 and #direct_es==2,'A single source/consumer needs no distributor inventory')
         prototypes.entity.belt.belt_speed=.0625
         prototypes.entity.box.tile_width=6;prototypes.entity.box.tile_height=6
         hubs.context=function()return {loader='loader',capacity=30,containers={{name='box',w=6,h=6}},selected='auto'}end
         local es,bs={},{}
         for i=1,21 do
          es[i]={entity_number=i,name='belt',position={x=.5,y=i*10+.5},direction=4}
          local r={name='bank'..i,base_time=1,ingredients={},products={}}
          bs[i]={entity_first=i,entity_last=i,offset_y=i*10,height=1,width=1,recipe_node=r}
          if i<=12 then
           r.products={{name='sand',type='item',count=i==12 and 2.206932 or 24.072}}
           bs[i].output_ports={{x=0,y=i*10,direction=4}}
          else
           r.ingredients={{name='sand',type='item',count=i==21 and 27.798932 or 29.9}}
           bs[i].inputs={{x=0,y=i*10,direction=4,ingredient='sand'}}
          end
         end
         require('junction_plan').apply(es,bs,{belt_in='belt',belt_out='belt',distribution_mode='containers'},22,{},{splitters={}})
         assert(#bs==24 and #bs[24].inputs==10 and #bs[24].output_ports==9)
         for k=22,23 do
          assert(#bs[k].inputs==6 and #bs[k].output_ports==5)
          for j,v in ipairs(bs[k].output_ports)do
           local p=bs[24].inputs[(k-22)*5+j]
           assert(p.flow_edge==v.flow_edge and not v.graph_terminal and p.graph_rate<=30)
           assert(math.abs(p.graph_rate*5-(k==22 and 144.432 or 122.566932))<1e-6)
          end
         end

        """)

    def test_container_inlets_face_the_actual_producer_after_placement(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={belt={type='transport-belt',tile_width=1,tile_height=1},
          loader={type='loader-1x1',tile_width=1,tile_height=1},
          box={type='container',tile_width=2,tile_height=2}}}
         local es={{entity_number=1,name='box',position={x=1,y=1}},
          {entity_number=2,name='belt',position={x=4.5,y=.5},direction=12},
          {entity_number=3,name='belt',position={x=3.5,y=.5},direction=12},
          {entity_number=4,name='loader',position={x=2.5,y=.5},direction=12,type='input'}}
         local inlet={x=4,y=0,direction=12,flow_edge=1,ingredient='sulfur'}
         local bs={{output_ports={{x=0,y=-10,direction=8,flow_edge=1}}},
          {pool_container=true,entity_first=1,entity_last=4,inputs={inlet}}}
         assert(require('container_distribution').approach(es,bs)==1)
         assert(inlet.x==0 and inlet.y==-3 and inlet.direction==8)
         assert(es[4].position.x==.5 and es[4].position.y==-.5 and es[4].direction==8)
         assert(inlet.flow_edge==1 and inlet.ingredient=='sulfur')
         assert(require('container_distribution').approach(es,bs)==0,'Refitting must be stable')
         -- An occupied top approach must retain a free side instead.
         es[#es+1]={entity_number=5,name='box',position={x=1,y=-2}}
         inlet.x,inlet.y,inlet.direction=4,0,12
         for n=2,4 do es[n].position={x=6.5-n,y=.5};es[n].direction=12 end
         require('container_distribution').approach(es,bs)
         assert(inlet.direction~=8,'Blocked top approach selected')
        """)

    def test_container_outlet_avoids_a_foreign_block_turning_trap(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={belt={type='transport-belt',tile_width=1,tile_height=1},
          loader={type='loader-1x1',tile_width=1,tile_height=1,filter_count=0},box={type='container',tile_width=2,tile_height=2}}}
         local module=require('container_distribution');local es={}
         local context={loader='loader',containers={{name='box',w=2,h=2}},selected='auto'}
         local _,outputs=module.emit(es,1,context,{belt_in='belt'},1,1,4,-2,'iron')
         local outlet=outputs[1];outlet.flow_edge=9;outlet.rate=.0125
         local primary={x=outlet.x,y=outlet.y,direction=outlet.direction,flow_edge=9}
         local last=#es;es[#es+1]={name='box',position={x=8,y=1}}
         local bs={{pool_container=true,entity_first=1,entity_last=last,inputs={},output_ports={outlet},product_out=primary},
          {entity_first=last+1,entity_last=last+1,inputs={{x=20,y=0,direction=4,flow_edge=9}}}}
         assert(module.approach(es,bs)==1)
         assert(outlet.direction~=4,'Do not aim a pool outlet into a nearby foreign production block')
         assert(primary.x==outlet.x and primary.y==outlet.y and primary.direction==outlet.direction)
         assert(outlet.flow_edge==9 and outlet.rate==.0125)
         assert(#es==last+1,'Refitting must not add transport')
         assert(module.approach(es,bs)==0,'Outlet refitting must be stable')
         -- A distant obstacle leaves plenty of turning space on the consumer side.
         es[last+1].position.x=16
         module.approach(es,bs,true)
         assert(outlet.direction==4 and primary.direction==4)
         assert(module.approach(es,bs,true)==0 and #es==last+1)
        """)

    def test_contended_pool_keeps_reserve_and_does_not_limit_exports(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
         local m=require('container_distribution')
         local function reach()return 9 end
         prototypes={entity={box={get_max_circuit_wire_distance=reach},belt={get_max_circuit_wire_distance=reach}}}
         defines={wire_connector_id={circuit_red=1}}
         local b={entity_number=1,name='box',position={x=4,y=0}}
         local c={entity_number=2,wires={{2,1,1,1}},control_behavior={decider_conditions={
           conditions={{first_signal={name='plastic'},constant=500}}}}}
         local p={stock_controller_id=2}
         local pool={pool_container=true,products={'plastic'},output_ports={p},inputs={{x=0,y=0,direction=4}}}
         local function producer(name)
          return {recipe_node={name=name,products={{name=name}},ingredients={{name='gas'}}}}
         end
         local function gate(other)
          local belt={name='belt',entity_number=3,position={x=1,y=0}}
          m.reserve_stock({pool,producer('plastic'),other},{['1,0']=belt},{b,c})
          return belt.control_behavior and belt.control_behavior.circuit_condition.constant
         end
         assert(not gate(nil) and gate(producer('fuel'))==120)
         p.graph_terminal=true;assert(not gate(producer('fuel')))
         p.graph_terminal=false;b.position.x=22;assert(not gate(producer('fuel')))
        """)

    def test_sparse_batch_quota_only_on_dedicated_intermediate(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
         local m=require('container_distribution')
         local function reach()return 9 end
         prototypes={entity={machine={type='assembling-machine',get_max_circuit_wire_distance=reach},
          belt={type='transport-belt',get_max_circuit_wire_distance=reach}}}
         defines={wire_connector_id={circuit_red=1},control_behavior={transport_belt={content_read_mode={entire_belt_hold=2}}}}
         local item={name='panel',count=.00625}
         local r={name='panel',factory={name='machine',count=1},physical_capacity_factor=12,products={item}}
         local src={recipe_node=r,product_out={x=2,y=0}}
         local dst={recipe_node={ingredients={{name='panel',amount=10}}}}
         local function limit(extra)
          local a={entity_number=1,name='machine',recipe='panel',position={x=0,y=0}}
          local b={entity_number=2,name='belt',position={x=2,y=0}}
          m.limit_batches({a,b},{['2,0']=b},{src,dst,extra})
          return a.control_behavior and a.control_behavior.circuit_condition.constant
         end
         assert(limit()==12 and not limit(dst))
         dst.recipe_node.ingredients[1].amount=1;item.count=1/1600
         assert(limit()==1 and not limit(dst))
         local a={entity_number=1,name='machine',recipe='panel',position={x=0,y=0}}
         local b={entity_number=2,name='belt',position={x=2,y=0}}
         local relay={entity_number=3,name='belt',position={x=8,y=0}}
         local target={entity_number=4,name='belt',bfh_paired_pickup={'panel','other'},position={x=15.5,y=1.5}}
         m.limit_batches({a,b,relay,target},{['2,0']=b,['15,1']=target},{src,dst})
         assert(target.control_behavior.circuit_read_hand_contents and not b.control_behavior)
         assert(a.wires[1][3]==3 and relay.wires[1][3]==4)
         dst.inputs=nil
         src.product_out.graph_terminal=true;assert(not limit())
         src.product_out.graph_terminal=nil;item.count=.5;assert(not limit())
         item.count=.00625;r.physical_capacity_factor=1;assert(not limit())
        """)

    def test_fractional_machine_transfer_uses_active_crafting_rate(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={belt={type='transport-belt',tile_width=1,tile_height=1},
          slow={type='inserter',tile_width=1,tile_height=1,inserter_pickup_position={x=0,y=-1},inserter_drop_position={x=0,y=1.2}},
          fast={type='inserter',tile_width=1,tile_height=1,inserter_pickup_position={x=0,y=-1},inserter_drop_position={x=0,y=1.2}},
          machine={type='assembling-machine',tile_width=1,tile_height=1}}}
         local transfer=require('transfer')
         transfer.rate=function(n)return n=='slow' and 1.42857 or 3.52941 end
         local function choose(factor)
          local es={{entity_number=1,name='belt',position={x=.5,y=-.5},direction=4},
           {entity_number=2,name='slow',position={x=.5,y=.5},direction=0},
           {entity_number=3,name='machine',position={x=.5,y=1.5},recipe='processed-fuel'}}
          local _,limits=transfer.apply(es,1,{inputs={{x=0,y=-1,ingredient='coal'}}},
           {name='processed-fuel',base_time=1,physical_capacity_factor=factor,
            ingredients={{type='item',name='coal',count=1.2400977272727283}},products={}},
           {transfer_mode='auto',belt_in='belt',belt_out='belt'},4,
           {available={slow=true,fast=true},inserters={'slow','fast'},loaders={},splitters={}}, {},{},function()end)
          assert(#limits==0);return es[2].name
         end
         assert(choose(100)=='fast','Unreachable burst headroom must not report a deficit when planned throughput fits')
         assert(choose(1)=='slow')
         assert(choose(1/.545643)=='fast','A fractionally used machine must not be starved while crafting')
         local es={{entity_number=1,name='belt',position={x=.5,y=-.5},direction=4},
          {entity_number=2,name='fast',position={x=.5,y=.5},direction=0},
          {entity_number=3,name='machine',position={x=.5,y=1.5},recipe='processed-fuel'}}
         local _,limits=transfer.apply(es,1,{inputs={{x=0,y=-1,ingredient='coal'}}},
          {name='processed-fuel',base_time=1,ingredients={{type='item',name='coal',count=4}},products={}},
          {transfer_mode='auto',belt_in='belt',belt_out='belt'},4,
          {available={slow=true,fast=true},inserters={'slow','fast'},loaders={},splitters={}}, {},{},function()end)
         assert(#limits==1 and limits[1].required==4,'A real planned deficit must still fail')
         prototypes.entity.loader={type='loader-1x1',tile_width=1,tile_height=1,belt_speed=.0625}
         transfer.rate=function(n)return n=='loader' and 30 or 7.2 end
         local function terminal(direction)
          es[1].direction=direction
          local _,issues=transfer.apply(es,1,{inputs={{x=0,y=-1,ingredient='sulfur'}}},
           {name='sulfuric-acid',base_time=1,physical_capacity_factor=2.5,
            ingredients={{type='item',name='sulfur',count=11},{type='fluid',name='water',count=220}},products={}},
           {transfer_mode='auto',belt_in='belt',belt_out='belt'},4,
           {available={fast=true,loader=true},inserters={'fast'},loaders={'loader'},splitters={}}, {},{},function()end)
          return #issues
         end
         assert(terminal(4)==1 and es[2].name=='fast')
         assert(terminal(8)==0 and es[2].name=='loader' and es[2].type=='input' and es[2].direction==8)

        """)

    def test_recipe_less_water_producer_has_a_routed_output_port(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={recipe={},entity={pump={type='offshore-pump',fluidbox_prototypes={{index=1,
          production_type='output',pipe_connections={{connection_type='normal',direction=0,
           positions={{x=0,y=-1}}}}}}}}}
         local ports,issues=require('fluids').ports({{entity_number=1,name='pump',position={x=.5,y=.5}}},
          {{entity_first=1,entity_last=1,machine_ids={},recipe_node={base_time=1,ingredients={},
            products={{name='water',type='fluid',count=300}}}}})
         assert(#issues==0 and #ports==1)
         assert(ports[1].fluid=='water' and ports[1].kind=='output' and ports[1].rate==300)
         assert(ports[1].x==0 and ports[1].y==-2)
        """)

    def test_parallel_fluid_port_cannot_be_trapped_under_another_fluid_tunnel(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={block={tile_width=1,tile_height=1},pipe={tile_width=1,tile_height=1},ug={tile_width=1,tile_height=1}}}
         package.loaded.pipe_pair={resolve=function()return 'ug',10 end}
         local es={{entity_number=1,name='block',position={x=5.5,y=.5},direction=0}}
         local _,fail=require('fluids').route(es,
          {{x=0,y=0,dir=4,fluid='heavy-oil'},{x=4,y=0,dir=12,fluid='sulfuric-acid'}},
          2,{pipe='pipe'},function()end)
         assert(fail==0)
         for _,e in ipairs(es)do
          assert(not (e.name=='ug' and e.position.x==.5 and e.position.y==.5),
           'The early oil escape must not tunnel through the later acid port')
         end
        """)

    def test_direct_templates_obey_manual_inserter_policy(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={blue={},green={},loader={}}}
         local transfer=require('transfer');local rates={blue=2,green=8,loader=15}
         transfer.rate=function(name)return rates[name]end
         local catalog={inserters={'blue','green'},loaders={'loader'},available={blue=true,green=true,loader=true}}
         local function choose(mode,need)return transfer.single_device({transfer_mode=mode},catalog,{},'belt',{},'input','blue',need)end
         assert(choose('multiple',1)=='blue')
         assert(choose('multiple',4)==nil,'Do not silently replace a manually restricted inserter with a loader')
         assert(choose('faster',4)=='green')
         local name,is_loader=choose('loaders',4);assert(name=='loader' and is_loader)
        """)

    def test_blacklist_filters_without_changing_other_players_and_rejects_conflicts(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={blue={localised_name='Blue arm',type='inserter'},green={localised_name='Green arm',type='inserter'},
          machine={localised_name='Machine',type='assembling-machine'}}}
         local work=require('generation_work')
         work.operation=function()return {blue_item='blue',green_item='green'}end
         local equipment=require('equipment');local blocked={blue=true}
         local filtered=equipment.items({},blocked)
         assert(not filtered.blue_item and filtered.green_item=='green')
         assert(equipment.items({}).blue_item=='blue','Do not mutate a shared catalog or another player')
         local list=require('entity_blacklist')
         local s={entity_blacklist=blocked,transfer_mode='multiple',inserter_in='blue'}
         assert(list.check(s)[1]=='bfh.blacklist-conflict')
         s.transfer_mode='auto';assert(not list.check(s),'An inactive manual choice is not an automatic-mode conflict')
         local ok,err=pcall(list.validate_entities,{{name='blue'}},s)
         assert(not ok and err[1]=='bfh.blacklist-generated')
         s.entity_blacklist.machine=true
         assert(list.check(s,{{factory={name='machine'}}})[1]=='bfh.blacklist-plan')
        """)

    def test_output_corner_accepts_both_own_header_feeds_but_not_a_foreign_belt(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local context={occupied={['0,0']='belt',['0,-1']='belt',['1,0']='belt'},
          cell_dir={['0,0']=8,['0,-1']=8,['1,0']=12},cell_kind={['0,0']='belt',['0,-1']='belt',['1,0']='belt'},
          block_cells={['0,0']=1,['0,-1']=1,['1,0']=1},source_owner=1,target_owner=2,
          endpoint_reservations={},reserved_taps={},source_key='0,0',target_key='0,4'}
         local options={sx=0,sy=0,tx=0,ty=4,start_dir=8,final_dir=8,target_free=true,max_distance=0,context=context}
         local plan,reason=require('routing').plan(options)
         assert(plan,reason)
         context.block_cells['1,0']=3
         local foreign,why=require('routing').plan(options)
         assert(not foreign and why=='blocked-source','Do not permit a foreign T connection')
        """)

    def test_routing_budget_accounts_for_added_pool_connections(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local search=require('layout_search');local b={{inputs={}}}
         assert(search.route_budget(b,'normal')==240000)
         for i=1,60 do b[1].inputs[i]={flow_edge=i}end
         assert(search.route_budget(b,'normal')==360000)
         for i=61,200 do b[1].inputs[i]={flow_edge=i}end
         assert(search.route_budget(b,'normal')==720000 and search.route_budget(b,'thorough')==nil)
        """)

    def test_layout_reserves_local_fluid_fanout_before_packing(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local blocks={{layout_left=0,layout_top=0,layout_width=5,layout_height=5},
          {layout_left=10,layout_top=0,layout_width=3,layout_height=3}}
         require('fluids').layout_clearance(blocks,{{block=1,x=5,y=1,dir=4},{block=1,x=1,y=-1,dir=0}})
         assert(blocks[1].layout_left==0 and blocks[1].layout_top==-4)
         assert(blocks[1].layout_width==9 and blocks[1].layout_height==9)
         assert(blocks[2].layout_width==3 and blocks[2].layout_left==10,'Solid-only blocks keep their size')
        """)

    def test_fluid_planner_preserves_a_turnable_solid_inlet_approach(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={belt={tile_width=1,tile_height=1,type='transport-belt'}}}
         local clear=require('fluids').solid_clearance(
          {{name='belt',position={x=5.5,y=.5},direction=4}},
          {{inputs={{x=5,y=0,direction=4}}}},{{x=2,y=0}})
         assert(clear['4,0'] and clear['3,0'])
         assert(not clear['2,0'],'A declared fluid mouth must remain available')
         local open=require('fluids').solid_clearance({},{{inputs={{x=5,y=0,direction=4}}}},{})
         assert(open['4,0'] and open['3,0'] and open['2,0'],'Reserve room to turn before a two-cell landing')
        """)

    def test_sealed_fluid_port_does_not_trigger_a_search_from_each_trunk_tile(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
          prototypes={entity={block={tile_width=1,tile_height=1},pipe={tile_width=1,tile_height=1}}}
          package.loaded.pipe_pair={resolve=function()return nil,0,'test' end}
          local work=require('generation_work')
          local visits=0
          work.route_visit=function()visits=visits+1;return visits<=100 end
          local es={}
          for _,a in ipairs({{19,0},{21,0},{20,-1},{20,1}}) do
            es[#es+1]={entity_number=#es+1,name='block',position={x=a[1]+.5,y=a[2]+.5}}
          end
          local _,fail=require('fluids').route(es,{{x=0,y=0,dir=4,fluid='water'},
            {x=5,y=0,dir=4,fluid='water'},{x=20,y=0,dir=4,fluid='water'}},5,{pipe='pipe'},function()end)
          assert(fail==1 and visits<12,'A sealed spur must fail locally and remain reported')
        """)

    def test_fluid_routes_preserve_pending_same_fluid_mouths_and_surface_landings(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
          prototypes={entity={block={tile_width=1,tile_height=1},pipe={tile_width=1,tile_height=1},ug={tile_width=1,tile_height=1}}}
          package.loaded.pipe_pair={resolve=function()return 'ug',10 end}
          local es={{entity_number=1,name='block',position={x=5.5,y=5.5}}}
          local _,fail=require('fluids').route(es,{{x=0,y=0,dir=0,fluid='water'},
            {x=10,y=0,dir=0,fluid='water'},{x=9,y=0,dir=0,fluid='water'}},2,{pipe='pipe'},function()end)
          assert(fail==0,'An earlier same-fluid route must preserve a pending machine opening')
          for _,e in ipairs(es)do if e.name=='ug'and e.position.x==9.5 and e.position.y==.5 then
            assert(e.direction==8,'Underground normal opening must face the machine')
          end end
          local path=require('generation_work').operation('fluid-search',nil,{p={x=0,y=0,dir=0,group='water'},
            targets={['8,0']=true},occupied={},network={['8,0']={group='water'}},reserved={},tunnels={},external_access={},
            required_surface={['1,0']=true},port_directions={},xmin=-5,xmax=15,ymin=-5,ymax=5,maxdist=10},true)
          assert(path)
          for _,edge in ipairs(path)do assert(not (edge.ax==1 and edge.ay==0)and not(edge.bx==1 and edge.by==0),
            'A reserved surface landing cannot be consumed by a later tunnel')end
        """)

    def test_special_space_exploration_inventories_are_not_distribution_containers(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
          local names={'se-delivery-cannon-chest','se-rocket-launch-pad','se-rocket-landing-pad','aai-storehouse','control-box'}
          package.loaded.equipment={items=function(_,excluded)
            local values={store_item='aai-storehouse',control_item='control-box'};local result={}
            for item,name in pairs(values)do if not(excluded and excluded[name])then result[item]=name end end;return result
          end,entities=function()return names end}
          defines={inventory={chest=1}};prototypes={entity={},item={store_item={subgroup={name='container-4'}},control_item={subgroup={name='production'}}}}
          for _,name in ipairs(names)do prototypes.entity[name]={tile_width=4,tile_height=4,get_inventory_size=function()return 100 end}end
          local storage=require('container_distribution');local catalog=storage.catalog({})
          assert(#catalog==1 and catalog[1].name=='aai-storehouse','Storage category, not inventory size, defines defaults')
          assert(#storage.catalog({},nil,nil,true)==2,'Special launch and delivery inventories are never selectable')
          local settings={container_name='aai-storehouse'};storage.set_allowed({},settings,'aai-storehouse',false)
          assert(settings.container_name=='auto'and #storage.catalog({},nil,settings.container_allowlist)==0)
          assert(#storage.catalog({})==1,'One player must not change another player defaults')
          storage.set_allowed({},settings,'control-box',true)
          catalog=storage.catalog({},nil,settings.container_allowlist)
          assert(#catalog==1 and catalog[1].name=='control-box','Unknown categories require explicit player selection')
          settings.container_allowlist['se-rocket-launch-pad']=true
          assert(#storage.catalog({},nil,settings.container_allowlist)==1)
        """)

    def test_many_producers_use_an_ordinary_collector_before_the_distributor(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        source=(release.ROOT/'junction_plan.lua').read_text(encoding='utf-8')
        pool=source[source.index('local function pool('):source.index('local function resource(')]
        lua.execute("local work=require('generation_work');local capacity=require('capacity');local containers=require('container_distribution');"+pool+"""
          prototypes={entity={belt={belt_speed=.0625},loader={filter_count=0},store={}}}
          local es,bs,sources,sinks={},{},{},{}
          for i=1,7 do
            local p={x=i,y=0,direction=8};bs[i]={entity_first=1,entity_last=0,inputs={},height=1,
              recipe_node={name='source',base_time=1,factory={count=1},products={{name='metal',type='item',count=85/7}}}}
            sources[i]={bi=i,port=p,rate=85/7}
          end
          for i=1,10 do
            local p={x=i,y=10,direction=8,ingredient='metal'}
            bs[7+i]={entity_first=1,entity_last=0,inputs={p},height=1,
              recipe_node={name='sink',base_time=1,factory={count=1},ingredients={{name='metal',type='item',count=8.5}},products={}}}
            sinks[i]={bi=7+i,port=p,rate=8.5}
          end
          local _,_,ok=pool(es,bs,'metal',sources,sinks,85,{belt_out='belt',container_context={loader='loader',
            selected='auto',containers={{name='store',w=4,h=4,slots=100}}}},1,0)
          assert(ok and #bs==19)
          assert(#bs[18].inputs==7 and #bs[18].output_ports==3)
          assert(#bs[19].inputs==3 and #bs[19].output_ports==10)
          local boxes=0;for _,e in ipairs(es)do if e.name=='store'then boxes=boxes+1 end end;assert(boxes==2)
          for i=8,17 do assert(math.abs(bs[i].inputs[1].graph_rate-8.5)<1e-8)end
          for _,p in ipairs(bs[18].output_ports)do assert(p.flow_edge and not p.graph_terminal)end
          local es,bs,sources,sinks={},{},{},{}
          for i=1,29 do
           local p={x=i,y=0,direction=8,ingredient='iron'}
           local r={base_time=1,ingredients={},products={}}
           bs[i]={entity_first=1,entity_last=0,inputs={},height=1,recipe_node=r}
           if i<=10 then
            r.products={{name='iron',type='item',count=26.1}}
            sources[i]={bi=i,port=p,rate=26.1}
           else
            bs[i].inputs={p};r.ingredients={{name='iron',type='item',count=261/19}}
            sinks[i-10]={bi=i,port=p,rate=261/19}
           end
          end
          local _,_,ok=pool(es,bs,'iron',sources,sinks,261,{belt_out='belt',container_context={loader='loader',
            selected='auto',containers={{name='store',w=6,h=6,slots=100}}}},1,0)
          assert(ok and #bs==32 and #bs[32].inputs==10)
          local edges={}
          for _,b in ipairs(bs)do
           for _,o in ipairs(b.output_ports or {})do assert(o.flow_edge and not edges[o.flow_edge]);edges[o.flow_edge]=true end
          end
          for i=11,#bs do for _,v in ipairs(bs[i].inputs)do
           assert(v.ingredient=='iron' and v.graph_rate<=30 and edges[v.flow_edge])
           edges[v.flow_edge]=nil
          end end
          assert(not next(edges))

        """)

    def test_container_inlets_match_nearby_producers_without_undersizing_transport(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
          prototypes={entity={belt={type='transport-belt',tile_width=1,tile_height=1,belt_speed=.0625},
            yellow={type='transport-belt',tile_width=1,tile_height=1,belt_speed=.03125},
            loader={type='loader-1x1',tile_width=1,tile_height=1,belt_speed=.0625},
            box={type='container',tile_width=4,tile_height=4}}}
          local function check(limited)
            local es={{name='belt',position={x=.5,y=.5},direction=8},{name='belt',position={x=20.5,y=.5},direction=8},
              {name='box',position={x=10,y=10}}}
            for _,x in ipairs({9,10})do for y=5,7 do es[#es+1]={name=y==7 and 'loader'or(limited and x==9 and'yellow'or'belt'),position={x=x+.5,y=y+.5},direction=8}end end
            local a={x=9,y=5,direction=8,flow_edge=2,graph_rate=10,layout_rate=10,ingredient='metal'}
            local b={x=10,y=5,direction=8,flow_edge=1,graph_rate=20,layout_rate=20,ingredient='metal'}
            local blocks={{entity_first=1,entity_last=1,output_ports={{x=0,y=0,direction=8,flow_edge=1}}},
              {entity_first=2,entity_last=2,output_ports={{x=20,y=0,direction=8,flow_edge=2}}},
              {entity_first=3,entity_last=#es,pool_container=true,inputs={a,b},output_ports={}}}
            require('container_distribution').approach(es,blocks)
            if limited then assert(a.flow_edge==2 and a.graph_rate==10,'Never move a 20/s feed onto a 15/s inlet')
            else assert(a.flow_edge==1 and a.graph_rate==20 and b.flow_edge==2 and b.graph_rate==10,'Nearby sockets must follow nearby producers')end
          end
          check(false);check(true)
        """)

    def test_boxed_fluid_mouth_reserves_an_escape_before_other_networks(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={wall={tile_width=1,tile_height=1},pipe={tile_width=1,tile_height=1},ug={tile_width=1,tile_height=1}}}
         package.loaded.pipe_pair={resolve=function()return 'ug',10 end}
         local es={};local function wall(x,y)es[#es+1]={entity_number=#es+1,name='wall',position={x=x+.5,y=y+.5}}end
         for y=0,6 do wall(2,y);wall(4,y)end
         for _,y in ipairs({0,3,6})do wall(3,y)end
         for x=-8,-1 do wall(x,0);wall(x,2)end
         local ps={{x=-10,y=0,dir=4,fluid='gas',external=true},
          {x=0,y=2,dir=12,fluid='gas',external=true},
          {x=3,y=1,dir=12,fluid='acid',kind='input'},
          {x=3,y=4,dir=12,fluid='acid',kind='input'},
          {x=-12,y=4,dir=4,fluid='acid',external=true}}
         local logs={};local _,fail=require('fluids').route(es,ps,#es+1,{pipe='pipe',link_mode='direct'},function(v)logs[#logs+1]=v end)
         assert(fail==0,table.concat(logs,'; '))
        """)

    def test_free_fluid_mouth_connects_directly_without_a_forced_underground_detour(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={pipe={tile_width=1,tile_height=1},ug={tile_width=1,tile_height=1}}}
         package.loaded.pipe_pair={resolve=function()return 'ug',10 end}
         local es={};local ps={{x=0,y=0,dir=0,fluid='water',kind='output'},
          {x=0,y=-1,dir=0,fluid='water',kind='input',external=true}}
         local _,fail=require('fluids').route(es,ps,1,{pipe='pipe',link_mode='direct'},function()end)
         assert(fail==0 and #es==2,'An adjacent open connection needs only two surface pipes')
         for _,e in ipairs(es)do assert(e.name=='pipe','Do not force an underground escape at an open mouth')end
        """)

    def test_fluid_strip_keeps_stages_touching_without_reserving_empty_aprons(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local blocks={
          {layout_left=0,layout_top=0,layout_width=3,layout_height=6,recipe_node={ingredients={{name='light'}},products={{name='gas'}}}},
          {layout_left=0,layout_top=0,layout_width=5,layout_height=5,recipe_node={ingredients={{name='crude'}},products={{name='heavy'}}}},
          {layout_left=0,layout_top=0,layout_width=3,layout_height=6,recipe_node={ingredients={{name='heavy'}},products={{name='light'}}}}}
         local shifts=require('layout').fluid_strip(blocks)
         assert(shifts[2].y==0 and shifts[3].y==5 and shifts[1].y==11)
         assert(shifts[2].x==0 and shifts[3].x==2 and shifts[1].x==2)
        """)

    def test_fluid_placement_affinities_use_real_ports_and_bounded_flow(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local function block(x,kind,rate)
          return {recipe_node={base_time=1,ingredients=kind=='input' and {{name='oil',count=rate}}or{},
           products=kind=='output' and {{name='oil',count=rate}}or{}},
           layout_fluid_ports={{x=x,y=0,kind=kind,fluid='oil',rate=rate}}}
         end
         local blocks={block(0,'output',30),block(10,'input',20),block(40,'input',20),block(50,'output',10)}
         local wires=require('flow_layout').fluid_wires(blocks)
         local supplied,received={},{}
         for _,w in ipairs(wires)do
          assert(w.source~=w.target and w.source_fluid==1 and w.target_fluid==1)
          supplied[w.source]=(supplied[w.source]or 0)+w.rate
          received[w.target]=(received[w.target]or 0)+w.rate
         end
         assert(#wires==3 and supplied[1]==30 and supplied[4]==10 and received[2]==20 and received[3]==20)
         assert(wires[1].source==1 and wires[1].target==2,'Prefer the nearby real fluid port')
         -- A hierarchy group exposes only its net demand, even though it retains internal ports.
         blocks[2].recipe_node.ingredients[1].count=5
         local net=0;for _,w in ipairs(require('flow_layout').fluid_wires(blocks))do if w.target==2 then net=net+w.rate end end
         assert(net==5,'Do not attract supply already consumed inside a compound')
        """)

    def test_square_pumps_leave_all_outlets_open(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        source=(release.ROOT/'control.lua').read_text(encoding='utf-8')
        def function(name):
            start=source.index('local function '+name+'(')
            return source[start:source.index('\nend',start)+4]
        lua.execute("""
         defines={direction={north=0,east=4,south=8,west=12}}
         local conn={direction=0,positions={{x=1,y=-1},{x=1,y=1},{x=-1,y=1},{x=-1,y=-1}}}
         prototypes={recipe={},entity={pump={type='offshore-pump',fluidbox_prototypes={
          {production_type='output',pipe_connections={conn}}}}}}
         local function to_underground()return 'ug' end
         local function entity_exists()return true end
         local function add_entity_cell(list,id,name,x,y,w,h,d)
          assert(name=='pump')
          list[id]={x=x,y=y,d=d}
          return id+1
         end
        """+function('get_fluid_connections')+'\n'+function('build_body')+"""
         for _,base in ipairs({0,4,8,12})do
          conn.direction=base
          local pumps={}
          build_body({products={{type='fluid'}}},5,13,3,3,'belt','belt','arm','arm',
            nil,'pump',0,0,0,0,0,1,pumps,false)
          assert(#pumps==5)
          for i,p in ipairs(pumps)do
           local dir=(base+p.d)%16
           assert(dir==(i%2==1 and 4 or 12))
           local x=p.x+(dir==4 and 3 or -1)
           for _,other in ipairs(pumps)do assert(x<other.x or x>=other.x+3)end
          end
         end
        """)

    def test_adjacent_chemical_inputs_can_turn_after_the_underground_landing(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={plant={tile_width=3,tile_height=3},pipe={tile_width=1,tile_height=1},ug={tile_width=1,tile_height=1}}}
         package.loaded.pipe_pair={resolve=function()return 'ug',10 end}
         local es={{entity_number=1,name='plant',position={x=5.5,y=1.5},direction=12},
                   {entity_number=2,name='plant',position={x=5.5,y=4.5},direction=12}}
         local ports={{x=3,y=2,dir=12,fluid='water'}, {x=3,y=0,dir=12,fluid='light-oil'},
           {x=7,y=2,dir=4,fluid='petroleum-gas'}, {x=3,y=5,dir=12,fluid='water'},
           {x=3,y=3,dir=12,fluid='light-oil'}, {x=7,y=5,dir=4,fluid='petroleum-gas'},
           {x=-2,y=0,dir=4,fluid='light-oil',external=true},
           {x=-2,y=3,dir=4,fluid='water',external=true},
           {x=12,y=2,dir=4,fluid='petroleum-gas',external=true,terminal=true}}
         local _,fail=require('fluids').route(es,ports,3,{pipe='pipe',link_mode='direct',external_face_x=-2},function()end)
         assert(fail==0,'Both adjacent inputs must be routed; the landing may turn before the input boundary')
        """)

    def test_pipe_escape_does_not_commit_a_landing_in_a_sealed_pocket(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={rail={tile_width=13,tile_height=1},wall={tile_width=11,tile_height=1},
          pipe={tile_width=1,tile_height=1},ug={tile_width=1,tile_height=1}}}
         package.loaded.pipe_pair={resolve=function()return 'ug',10 end}
         local es={{entity_number=1,name='rail',position={x=9.5,y=-.5},direction=0},
          {entity_number=2,name='rail',position={x=9.5,y=1.5},direction=0},
          {entity_number=3,name='wall',position={x=10.5,y=.5},direction=0}}
         local _,fail=require('fluids').route(es,{{x=0,y=0,dir=4,fluid='water'}},4,{pipe='pipe'},function()end)
         assert(fail==0)
         for _,e in ipairs(es)do
          assert(not (e.name=='ug' and e.position.x==.5 and e.position.y==.5),
           'Leave the source available instead of committing its only exit into a two-cell pocket')
         end
        """)

    def test_fluid_route_around_large_block_bounds_search_work(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={block={tile_width=20,tile_height=20},pipe={tile_width=1,tile_height=1},ug={tile_width=1,tile_height=1}}}
         package.loaded.pipe_pair={resolve=function()return 'ug',10 end}
         local visits=0;local work=require('generation_work')
         work.route_visit=function()visits=visits+1;return true end
         local es={{entity_number=1,name='block',position={x=20,y=0},direction=0}}
         local _,fail=require('fluids').route(es,
          {{x=0,y=0,dir=4,fluid='water',external=true},{x=40,y=0,dir=12,fluid='water',external=true}},
          2,{pipe='pipe'},function()end)
         assert(fail==0 and #es>1)
         assert(visits<250,'A simple obstacle must not consume the search budget in remote detours')
        """)

    def test_full_auto_retries_capacity_rejection_before_reporting_it(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local c=require('capacity')
         assert(c.retry_error('auto_equipment',{'bfh.container-loader-slow','copper-ore'},false))
         assert(c.retry_error('auto_equipment',{'bfh.auto-transfer-unsupported'},false))
         assert(not c.retry_error('auto_equipment',{'bfh.container-loader-slow'},true),'The fastest retry must be bounded')
         assert(not c.retry_error('loaders',{'bfh.container-loader-slow'},false),'Respect explicit manual equipment')
         assert(not c.retry_error('auto_equipment',{'bfh.blacklist-plan'},false),'A blacklist conflict is not a capacity retry')
        """)

    def test_wide_external_bank_respects_inlet_face(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path="+json.dumps(release.ROOT.as_posix()+"/?.lua;")+"..package.path")
        lua.execute("""
         prototypes={entity={belt={type='transport-belt',tile_width=1,tile_height=1,belt_speed=.0625},
          loader={type='loader-1x1',belt_speed=.0625,filter_count=0},store={type='container'}}}
         require('container_distribution').context=function()
          return {selected='auto',capacity=30,loader='loader',containers={{name='store',w=6,h=6}}}
         end
         local es={{name='belt',position={x=0.5,y=0.5}}}
         local inputs={}
         for i=1,8 do inputs[i]={ingredient='ore',x=0,y=i,graph_rate=26} end
         local plan=require('external_inputs')
         local entries=plan.plan(es,{{inputs=inputs}}, {},{belt_in='belt',belt_out='belt',distribution_mode='containers'},2)
         local seen={}
         for _,v in ipairs(entries) do if v.block then seen[v.input]=true end end
         for _,p in ipairs(inputs)do assert(seen[p])end
         local count=0
         for _,e in ipairs(es)do if e.name=='store' then count=count+1 end end
         assert(count==2)
        """)

    def test_compact_space_inputs_follow_consumers_without_label_tunnels(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local plan=require('external_inputs')
         script={active_mods={DisplayPlatesForked=true}}
         local belt={tile_width=1,tile_height=1,type='transport-belt',belt_speed=0.125}
         prototypes={entity={belt=belt,['copper-display-small']={tile_width=1,tile_height=1}}}
         local settings={belt_in='belt',compact_space=true}
         local es={{name='belt',position={x=10.5,y=0.5}},{name='belt',position={x=10.5,y=10.5}}}
         local blocks={{inputs={{ingredient='a',graph_rate=2,y=9},{ingredient='b',graph_rate=1,y=4}}}}
         local entries,face=plan.plan(es,blocks,{},settings,3,nil,true)
         local ports=plan.interface(entries)
         assert(#es==6 and face==6 and ports[1].name=='b' and ports[1].y==4 and ports[2].y==9)
         local count,missing=require('display_plates').add(es,blocks,ports,settings,
          function()error('No label tunnels in orbit')end,function()end)
         assert(count==2 and missing==0 and #es==8)
         for i=1,2 do assert(es[6+i].position.x==face+.5 and ports[i].x==face) end
        """)

    def test_external_container_demand_is_per_inlet_not_per_recipe(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local plan=require('external_inputs')
         local a={ingredient='copper-ore',graph_rate=28};local b={ingredient='copper-ore',graph_rate=28};local c={ingredient='copper-ore',graph_rate=29}
         local block={recipe_node={base_time=1,ingredients={{name='copper-ore',count=85}}},inputs={a,b,c}}
         assert(plan.input_rate(block,a)==28 and plan.input_rate(block,c)==29,'Do not require85/s from each30/s loader')
         a.graph_rate=nil;b.graph_rate=nil;c.graph_rate=nil
         assert(math.abs(plan.input_rate(block,a)-85/3)<1e-8)
         a.graph_rate=25;b.array_supply_rate=30
         assert(plan.input_rate(block,c)==30,'Subtract known inlet shares before distributing the remainder')
        """)

    def test_container_context_uses_fastest_loader_when_belts_are_faster(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         package.loaded.equipment={items=function()return{}end,entities=function()return{}end}
         package.loaded.transfer={catalog=function()return{loaders={'yellow','red'},items={}}end}
         game={forces={player={}}}
         prototypes={entity={yellow={belt_speed=.03125},red={belt_speed=.0625},blue={belt_speed=.09375}}}
         local c=require('container_distribution').context{belt_in='blue',loader_name='auto'}
         assert(c.loader=='red'and c.capacity==30,
          'A faster researched belt must not make automatic storage select the slowest loader')
        """)

    def test_storage_loader_ceiling_splits_furnace_banks(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={blue={belt_speed=.09375}}}
         local r={base_time=1,factory={count=128},ingredients={{name='ore',count=80}},products={{name='plate',count=80}}}
         local groups,demands,overload=require('capacity').split(r,{belt_in='blue',belt_out='blue',loader_capacity=30})
         assert(not overload and groups>=3)
         for _,d in ipairs(demands)do assert(d.capacity<=30,'Storage transfer must use actual loader capacity')end
         local counts=require('flow_partition').counts(r,128,{belt_in='blue',belt_out='blue',loader_capacity=30},groups)
         for _,n in ipairs(counts or{})do assert(n*80/128<=30,'Packing must preserve the loader ceiling')end
        """)

    def test_auto_surface_prefers_home_orbit_and_respects_pins(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local m=require('surface_compat')
         local home={index=1,name="nauvis",properties={gravity=10}}
         local other={index=2,name="belt",properties={gravity=0}}
         local orbit={index=6,name="Nauvis Orbit",properties={gravity=0}}
         game={surfaces={[1]=home,[2]=other,[6]=orbit}}
         game.get_surface=function(i)return game.surfaces[i]end
         local player={surface=home,force={get_surface_hidden=function(s)return s.hidden end}}
         m.context=function(s)return s end
         prototypes={entity={assembler={surface_conditions={{property="gravity",max=0}}}},
                     recipe={ground={surface_conditions={{property="gravity",min=1}}}}}
         local space={{name="science",factory={name="assembler"}}}
         local settings={target_surface_index=0}
         assert(m.choose(settings,player,space)==orbit and settings.target_surface_index==0)
         assert(m.choose({},player,{{name="ground"}})==home)
         assert(m.choose({target_surface_index=-1},player,space)==home)
         assert(m.choose({target_surface_index=1},player,space)==home)
         assert(m.choose({resolved_surface_index=2},player,space)==other)
         orbit.hidden=true
         assert(m.choose(settings,player,space)==other)
         local target,why=m.choose(settings,player,{space[1],{name="ground"}})
         assert(not target and why[1]=="bfh.surface-no-match")
         other.hidden=true
         assert(not m.choose(settings,player,space))
        """)

    def test_surface_compatibility_checks_properties_and_space_collision_rules(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local m=require('surface_compat')
         local orbit={properties={pressure=0},forbidden_layers={space=true}}
         assert(not m.allowed({collision_mask={layers={space=true}}},orbit))
         assert(m.allowed({collision_mask={layers={object=true}}},orbit))
         assert(not m.allowed({tile_buildability_rules={{colliding_tiles={layers={space=true}}}}},orbit))
         assert(not m.allowed({surface_conditions={{property='pressure',min=100}}},orbit))
         assert(m.allowed({surface_conditions={{property='pressure',max=100}}},orbit))
         assert(not m.allowed({collision_mask={layers={ground=true}}},{properties={},forbidden_layers={ground=true}}))
        """)

    def test_surface_filter_does_not_pollute_user_blacklist_or_change_captured_target(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local m=require('surface_compat')
         m.context=function()return{properties={},forbidden_layers={space=true}}end
         prototypes={entity={earth={collision_mask={layers={space=true}}},pole={}}}
         local original={entity_blacklist={bad=true},target_surface_index=0}
         local filtered=m.settings(original,{index=7,name='orbit'},{item='earth',post='pole'})
         assert(filtered.entity_blacklist.earth and filtered.entity_blacklist.bad)
         assert(not original.entity_blacklist.earth and original.resolved_surface_index==nil)
         game={get_surface=function(index)return index end}
         assert(m.resolve(filtered,{surface={index=9}})==7,'Moving player must not change a captured generation target')
         assert(m.resolve(original,{surface={index=9}})==9,'Current-surface option must resolve at queue time')
        """)

    def test_even_producer_balances_before_a_slower_storage_connection(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={belt={type='transport-belt',belt_speed=.125},split={type='splitter',belt_speed=.125}}}
         local es={{name='belt',entity_number=1,position={x=.5,y=.5},direction=4}}
         local b={product_out={x=0,y=0,direction=4},products={'plate'}}
         local id=require('lane_balance').attach(es,1,b,48,{belt_out='belt',loader_capacity=30},2,{plate=30},'split')
         assert(id>2 and b.balanced_output,'Even producer banks must balance before30/s loaders receive a60/s single-lane stream')
        """)

    def test_collector_input_respects_single_lane_capacity(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={yellow={type='transport-belt',belt_speed=.03125},red={type='transport-belt',belt_speed=.0625},
          yl={filter_count=0,belt_speed=.03125},rl={filter_count=0,belt_speed=.0625}}}
         local es={};local ctx={loader='rl',loaders={'yl','rl'},auto_belts={'yellow','red'},selected='auto',containers={{name='box',w=4,h=4,slots=48}},input_rates={15},input_fractions={.5},output_rates={5}}
         local inputs=require('container_distribution').emit(es,1,ctx,{belt_in='red'},1,1,10,0,'plate')
         assert(inputs[1].flow_belt=='red','15/s on one lane requires30/s transport')
        """)

    def test_parallel_producer_keeps_two_ports_when_loader_is_slower_than_belt(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         package.loaded.transfer={rate=function()return 30 end,single_device=function()return 'arm',false end}
         prototypes={entity={machine={tile_width=3,tile_height=3},belt={belt_speed=.125},split={belt_speed=.125}},recipe={wire={products={{name='wire',amount=2}}}}}
         local r={name='wire',base_time=1,factory={name='machine',count=20},ingredients={{name='plate',count=30}},products={{name='wire',count=60}}}
         assert(require('parallel_solid').plan(r,{transfer_mode='auto',belt_in='belt',belt_out='belt',loader_capacity=30},{loaders={'loader'},splitters={'split'}}),'A split bank must retain the two-port template above loader capacity')
         local es={};local _,_,b=require('parallel_solid').build(r,{belt_in='belt',belt_out='belt',loader_capacity=30},{input='arm',output='loader',out_split='split'},0,0,1,es,function(_,_,_,_,_,id)return id end)
         assert(#b.output_ports==2,'A60/s belt cannot justify merging two30/s loader feeds')
         assert(b.balanced_output,'Verified parallel loader banks preserve both lanes')
        """)

    def test_pool_branch_belt_uses_its_flow_instead_of_an_unrelated_fast_tier(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={yellow={belt_speed=.03125},red={belt_speed=.0625}}}
         local m=require('container_distribution');local c={auto_belts={'yellow','red'}}
         assert(m.branch_belt(c,'red',12)=='yellow')
         assert(m.branch_belt(c,'red',20)=='red')
         assert(m.branch_belt(c,'red',8,.5)=='red','A half-lane feeder must carry the full requested lane flow')
         assert(m.branch_belt({},'red',12)=='red','Manual choices must remain explicit')
        """)

    def test_internal_pool_stock_bypass_is_thresholded_and_shared(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={belt={type='transport-belt',tile_width=1,tile_height=1},
          loader={type='loader-1x1',tile_width=1,tile_height=1,filter_count=0},
          box={type='container',tile_width=3,tile_height=3},
          decider={type='decider-combinator',tile_width=1,tile_height=2}},item={['copper-plate']={stack_size=100}}}
         defines={wire_connector_id={circuit_red=1,combinator_input_red=2,combinator_output_green=3}}
         local es={};local ctx={loader='loader',controller='decider',internal=true,
          containers={{name='box',w=3,h=3,slots=48}},selected='auto'}
         local _,outs=require('container_distribution').emit(es,1,ctx,{belt_in='belt'},1,2,10,0,'copper-plate')
         assert(es[1].bar==nil,'Do not reduce a buffer inventory to a single slot')
         local control
         for _,e in ipairs(es)do if e.name=='decider'then control=e end end
         assert(control and outs[1].stock_controller_id==control.entity_number and outs[2].stock_controller_id==control.entity_number)
         local d=control.control_behavior.decider_conditions
         assert(d.conditions[1].first_signal.name=='copper-plate'and d.conditions[1].constant==500 and d.conditions[1].comparator=='>')
         assert(d.outputs[1].constant<0 and d.outputs[1].copy_count_from_input==false)
        """)

    def test_container_branch_buffers_bound_transit_without_filling_long_belts(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={belt={type='transport-belt',belt_speed=.03125}}}
         defines={wire_connector_id={circuit_red=1},control_behavior={transport_belt={content_read_mode={entire_belt_hold=2}}}}
         local es={{entity_number=1,name='belt',position={x=.5,y=.5}},
          {entity_number=2,name='belt',position={x=1.5,y=.5}}}
         local blocks={{output_ports={{flow_buffer={gate={x=0,y=0},reader={x=1,y=0},tiles=100,rate=.01,item='iron-plate'}}}}}
         local n=require('container_distribution').regulate(es,blocks,{belt_in='belt',belt_out='belt'})
         assert(n==1 and es[2].control_behavior.circuit_contents_read_mode==2)
         assert(es[1].control_behavior.circuit_condition.constant==34,
          'A full loader and closed gate must not lock an empty consumer branch')
         blocks[1].output_ports[1].flow_buffer.prefix_tiles=4
         game={forces={player={belt_stack_size_bonus=2}}}
         require('container_distribution').regulate(es,blocks,{belt_in='belt',belt_out='belt'})
         assert(es[1].control_behavior.circuit_condition.constant==178,
          'Upstream route and stacked belts require proportional headroom')
         blocks[1].output_ports[1].flow_buffer.delivery_tiles=require('container_distribution').delivery_tiles(es,{entity_first=1,entity_last=2})
         require('container_distribution').regulate(es,blocks,{belt_in='belt',belt_out='belt'})
         assert(es[1].control_behavior.circuit_condition.constant==226,
          'Consumer delivery headers are included in the native whole-belt count')
         table.insert(es,1,{entity_number=3,name='belt',position={x=100.5,y=.5}})
         require('container_distribution').regulate(es,blocks,{belt_in='belt',belt_out='belt'})
         assert(es[2].control_behavior.circuit_condition.constant==226,'Routing list changes must not change captured delivery headroom')
         assert(es[2].wires[1][1]==1 and es[2].wires[1][3]==2)
         -- Shared pools with a stock bypass need transit stock, not full unrelated belts.
         local f=blocks[1].output_ports[1].flow_buffer
         f.stock_controller_id=4;f.delivery_tiles=200
         es[4]={entity_number=4,name='controller',position={x=0,y=2}}
         prototypes.entity.controller={type='decider-combinator'}
         defines.wire_connector_id.circuit_green=3
         defines.wire_connector_id.combinator_output_green=4
         require('container_distribution').regulate(es,blocks,{})
         assert(es[2].control_behavior.circuit_condition.constant==179)
         f.rate=5
         require('container_distribution').regulate(es,blocks,{})
         assert(es[2].control_behavior.circuit_condition.constant==1177)
         f.stock_controller_id=nil;f.rate=.01
         require('container_distribution').regulate(es,blocks,{})
         assert(es[2].control_behavior.circuit_condition.constant==4978)
        """)

    def test_silo_unloader_keeps_satellite_in_cargo(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         package.loaded.transfer={rate=function()return 100 end,
          single_device=function()return 'inserter',false end}
         prototypes={entity={silo={type='rocket-silo',tile_width=9,tile_height=9,fixed_recipe={name='rocket-part'}},
          inserter={filter_count=5}}}
         local r={name='satellite',base_time=1,ingredients={},products={{name='telemetry'..string.char(31)..'rare',count=.125}}}
         for i=1,5 do r.ingredients[i]={name='ingredient-'..i,count=.1}end
         local es={};local function build()
          return require('many_solid').build(r,{belt_in='belt',belt_out='belt'},'silo',1,0,0,1,es,
           {available={['long-handed-inserter']=true}},{},'ug','ug')
         end
         local _,_,meta=build();assert(meta.launch_products and not meta.product_out)
         local unloaders=0
         for _,e in ipairs(es)do
          if e.name=='silo'then assert(e.launch_to_orbit_automatically)end
          if e.use_filters then
           unloaders=unloaders+1
           assert(e.filters[1].name=='telemetry' and e.filters[1].quality=='rare')
           assert(e.filter_mode=='whitelist')
          end
         end
         assert(unloaders==0,'Launch products must be unloaded from a landing pad, never from the silo')
         for _,e in ipairs(es)do
          if e.name=='belt' and e.position.y==3.5 then assert(e.position.x<=5.5) end
         end
         prototypes.entity.silo={type='assembling-machine',tile_width=3,tile_height=3}
         prototypes.entity.ug={max_underground_distance=7}
         for i=6,7 do r.ingredients[i]={name='ingredient-'..i,count=.1} end
         es={};assert(build())
         local ends={}
         for _,e in ipairs(es)do if e.name=='belt' or e.name=='ug' then
          local y=e.position.y;ends[y]=math.max(ends[y] or 0,e.position.x)
         end end
         assert(ends[2.5]==7.5 and ends[3.5]==5.5 and ends[10.5]==6.5)

        """)

    def test_launch_products_share_one_named_pad_and_filtered_output(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         local waiting=false
         package.loaded.equipment={items=function(_,excluded)if waiting then error('WAIT')end;return excluded and excluded['cargo-landing-pad'] and {} or {pad='cargo-landing-pad'}end,
          entities=function(_,_,items)return items.pad and {'cargo-landing-pad'} or {}end}
         package.loaded.transfer={single_device=function()return 'inserter',false end}
         prototypes={entity={silo={type='rocket-silo'},['cargo-landing-pad']={tile_width=8,tile_height=8},
          inserter={filter_count=5},belt={belt_speed=.03125}}}
         game={forces={player={}},tick=10};script={active_mods={['space-exploration']='test'}}
         local function fixture()
          local es={{name='silo',entity_number=1},{name='silo',entity_number=2}};local bs={}
          for i=1,2 do bs[i]={launch_products=true,entity_first=i,entity_last=i,offset_y=i*10,height=9,
           products={'telemetry'},recipe_node={base_time=1,products={{name='telemetry',count=.125}}}}end
          return es,bs
         end
         local es,bs=fixture();waiting=true
         assert(not pcall(require('launch_products').apply,es,bs,{belt_out='belt'},3,{},{}))
         assert(#es==2 and bs[1].launch_products and #bs[1].recipe_node.products==1,
          'A yielded equipment lookup must not consume or mutate launch metadata')
         waiting=false
         require('launch_products').apply(es,bs,{belt_out='belt',launch_pad_name='dedicated'},3,{},{} )
         assert(#bs==3 and #bs[1].recipe_node.products==0 and #bs[2].recipe_node.products==0)
         assert(bs[3].recipe_node.products[1].count==.25 and bs[3].output_ports[1].share==1)
         assert(es[1].tags.landing_pad_name=='dedicated' and es[2].tags.landing_pad_name=='dedicated')
         local pads,filtered=0,0
         for _,e in ipairs(es)do
          if e.name=='cargo-landing-pad'then pads=pads+1;assert(e.tags.name=='dedicated')end
          if e.use_filters then filtered=filtered+1;assert(e.filters[1].name=='telemetry')end
         end
         assert(pads==1 and filtered==1)
         local multi_es,multi_bs=fixture()
         multi_bs[2].recipe_node.products[1].name='telemetry'..string.char(31)..'rare'
         require('launch_products').apply(multi_es,multi_bs,{belt_out='belt'},3,{},{} )
         local multi=multi_bs[3]
         for _,port in ipairs(multi.output_ports)do
          local named=multi.product_outs[port.product]
          assert(named~=port and named.x==port.x and named.y==port.y,
           'Rotation and translation traverse both port lists; aliases would move a shared port twice')
          named.x=named.x+1;assert(named.x~=port.x)
         end

         es,bs=fixture();local ok,reason=pcall(require('launch_products').apply,es,bs,
          {belt_out='belt',entity_blacklist={['cargo-landing-pad']=true}},3,{},{} )
         assert(not ok and reason[1]=='bfh.launch-no-pad','A forbidden landing pad must not be generated')
        """)

    def test_landing_pad_blueprint_preserves_forced_build_grid(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={pad={type='cargo-landing-pad',build_grid_size=2}}}
         local bp={get_blueprint_entities=function()return {{name='pad',position={x=3,y=-5}}}end}
         local origin=require('launch_products').align_blueprint(bp)
         assert(origin.x==1 and origin.y==1)
         assert(bp.blueprint_absolute_snapping and bp.blueprint_snap_to_grid.x==2)
         assert((3+origin.x)%2==0 and (-5+origin.y)%2==0,
          'The pad and its unloader must move together onto the native building grid')
        """)

    def test_corner_fluid_connection_uses_explicit_face_direction(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("prototypes={entity={chem={fluidbox_prototypes={{production_type='input',pipe_connections={{direction=0,positions={{x=-1,y=-1},{x=1,y=-1},{x=1,y=1},{x=-1,y=1}}}}}}}}}")
        source=(release.ROOT/'control.lua').read_text(encoding='utf8')
        start=source.index('local function get_fluid_connections(')
        end=source.index('\nend\n',start)+5
        get_connections=lua.execute(source[start:end]+'\nreturn get_fluid_connections')
        for direction in (0,4,8,12):
            self.assertEqual(get_connections('chem',3,3,direction)[1]['dir'],direction,
                             'A corner coordinate alone cannot identify the connection face')

    def test_forced_grid_is_applied_before_blueprint_serialisation(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={pad={type='cargo-landing-pad',build_grid_size=2},belt={type='transport-belt'}}}
         local launch=require('launch_products');local orientation=require('orientation')
         for turn=0,3 do
          local es={{name='pad',position={x=-113,y=86}},
           {name='belt',position={x=-108.5,y=82.5},drop_position={x=-107.5,y=82.5}}}
          for _,e in ipairs(es)do orientation.entity(e,turn)end
          local dx=es[2].position.x-es[1].position.x;local dy=es[2].position.y-es[1].position.y
          local port={x=math.floor(es[2].position.x),y=math.floor(es[2].position.y),direction=4}
          local inputs={port};local outputs={{x=port.x,y=port.y,sources={port}}}
          launch.align_entities(es,inputs,outputs)
          assert(es[1].position.x%2==0 and es[1].position.y%2==0,'Native pad snapping must not move the pad independently')
          assert(es[2].position.x-es[1].position.x==dx and es[2].position.y-es[1].position.y==dy)
          assert(port.x==math.floor(es[2].position.x) and outputs[1].x==port.x,'Shared port must move exactly once')
          local x,y=es[2].position.x,es[2].position.y;launch.align_entities(es,inputs,outputs)
          assert(es[2].position.x==x and es[2].position.y==y,'Alignment must be stable')
         end
        """)

    def test_fluid_grid_leaves_every_input_mouth_free_and_unloads_onto_belts(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         defines={direction={north=0,east=4,south=8,west=12}}
         local function connection(positions)return {connection_type='normal',direction=0,positions=positions}end
         prototypes={entity={chem={type='assembling-machine',tile_width=3,tile_height=3,fluidbox_prototypes={
          {index=1,production_type='input',pipe_connections={connection({{x=-1,y=-1},{x=1,y=-1},{x=1,y=1},{x=-1,y=1}})}},
          {index=2,production_type='input',pipe_connections={connection({{x=1,y=-1},{x=1,y=1},{x=-1,y=1},{x=-1,y=-1}})}}}},
          belt={type='transport-belt',tile_width=1,tile_height=1},arm={type='inserter',tile_width=1,tile_height=1}},
          recipe={sulfur={ingredients={{name='water',type='fluid'},{name='gas',type='fluid'}},products={{name='sulfur',type='item'}}}}}
         get_machine_name=function(r)return 'chem'end;get_entity_size=function()return 3,3 end
         get_machine_count=function(r)return r.factory.count end
         get_fluid_ingredients=function()return {'water','gas'}end;get_fluid_products=function()return {}end
         get_ingredient_names=function()return {}end;get_solid_products=function()return {'sulfur'}end
         to_pipe_underground=function()return 'ug'end
         add_entity_cell=function(es,id,name,x,y,w,h,d,extra,ox,oy)
          local e={entity_number=id,name=name,position={x=x+ox+w/2,y=y+oy+h/2},direction=d}
          for k,v in pairs(extra or {})do e[k]=v end;es[#es+1]=e;return id+1
         end
        """)
        source=(release.ROOT/'control.lua').read_text(encoding='utf8')
        def function_text(name):
            start=source.index('local function '+name+'(')
            return source[start:source.index('\nend\n',start)+5]
        build=lua.execute(function_text('get_fluid_connections')+'\n'+function_text('build_block_fluid_grid')+'\nreturn build_block_fluid_grid')
        lua.globals().build_grid=build
        lua.execute("""
         for _,mode in ipairs({'independent','direct'})do for _,count in ipairs({2,3,8,15})do
          local r={name='sulfur',base_time=1,factory={count=count},ingredients={{name='water',type='fluid',count=30*count},
           {name='gas',type='fluid',count=30*count}},products={{name='sulfur',type='item',count=2*count}}}
          local es={};local _,_,meta=build_grid(r,0,0,{belt_out='belt',inserter_out='arm',link_mode=mode},1,es,{})
          meta.entity_first=1;meta.entity_last=#es;meta.recipe_node=r
          local ports=require('fluids').ports(es,{meta});assert(#ports==count*2)
          local cells={}
          for _,e in ipairs(es)do local p=prototypes.entity[e.name];local x=math.floor(e.position.x-p.tile_width/2);local y=math.floor(e.position.y-p.tile_height/2)
           for xx=x,x+p.tile_width-1 do for yy=y,y+p.tile_height-1 do cells[xx..','..yy]=e.name end end
          end
          for _,p in ipairs(ports)do assert(not cells[p.x..','..p.y],'An output device blocks a fluid inlet')end
          local arms=0;for _,e in ipairs(es)do if e.name=='arm'then
           arms=arms+1;local dx=e.direction==12 and 1 or -1
           assert(cells[math.floor(e.position.x+dx)..','..math.floor(e.position.y)]=='belt','Unloader must drop onto its output belt')
          end end;assert(arms==count)
         end end
        """)

    def test_independent_banks_route_locally_before_packing_complete_footprints(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         prototypes={entity={machine={tile_width=1,tile_height=1},pipe={tile_width=1,tile_height=1}}}
         local fluid=require('fluids');local calls=0
         fluid.ports=function(es,bs)
          assert(#es==1 and #bs==1,'An independent bank must not see neighbours while routing')
          return {},{}
         end
         fluid.route=function(es,ports,id)
          calls=calls+1
          es[#es+1]={entity_number=id,name='pipe',position={x=es[1].position.x-2,y=.5}}
          return id+1,0
         end
         local es={{entity_number=1,name='machine',position={x=.5,y=.5}},
          {entity_number=2,name='machine',position={x=1.5,y=.5}}}
         local bs={}
         for i=1,2 do local port={x=i-1,y=0};bs[i]={entity_first=i,entity_last=i,offset_x=i-1,offset_y=0,width=1,height=1,
          product_out=port,output_ports={port},recipe_node={x=123}}end
         local id,fail,result=fluid.independent(es,bs,100,{},function()end,6)
         assert(calls==2 and fail==0 and id==102 and #result==4)
         assert(es[1].position.x==.5 and es[2].position.x==1.5,'Routing must not mutate the immutable template input')
         assert(bs[1].entity_first==1 and bs[1].entity_last==2 and bs[2].entity_first==3 and bs[2].entity_last==4)
         assert(result[4].position.x-result[1].position.x>=2,'Finished pipe footprints must be separated')
         assert(bs[1].product_out.x==math.floor(result[1].position.x),'Shared port metadata moved twice')
         assert(bs[2].product_out.x==math.floor(result[3].position.x))
         assert(bs[1].recipe_node.x==123,'Recipe values are not placement coordinates')
        """)

    def test_batched_input_loop_preserves_pickup_and_reserves_return_columns(self):
        from lupa.lua52 import LuaRuntime
        lua=LuaRuntime()
        lua.execute("package.path=" + json.dumps(release.ROOT.as_posix() + "/?.lua;") + "..package.path")
        lua.execute("""
         package.loaded.transfer={rate=function()return 1 end}
         local loops=require('input_loops')
         prototypes={entity={machine={tile_width=3,tile_height=3},belt={type='transport-belt'},arm={type='inserter'},['long-handed-inserter']={type='inserter',inserter_pickup_position={x=0,y=-2},inserter_drop_position={x=0,y=2.2}}}}
         local function fixture(width)
          width=width or 15
          local es={};local function add(name,x,y,d)es[#es+1]={name=name,entity_number=#es+1,position={x=x+.5,y=y+.5},direction=d}end
          for _,side in ipairs({{0,1,2,4},{width-1,width-2,width-3,12}})do
           add('belt',side[1],5,8);add('belt',side[1],26,side[4]);add('belt',side[2],26,side[4]);add('arm',side[3],26,(side[4]+8)%16)
          end
          return es,{offset_x=0,offset_y=0,width=width,height=28,ing_count=3,ingredients={'a','b','batch'},inputs={{x=6,y=2}},products={'science'}}
         end
         local r={ingredients={{name='a',count=1},{name='b',count=1},{name='batch',count=.125}},base_time=1,factory={name='machine'}}
         local opt={transfer_mode='auto',belt_in='belt',transport_quality='normal'}
         local catalog={available={['long-handed-inserter']=true}}
         local es,m=fixture();local id,n=loops.apply(es,1,m,r,14,opt,100,catalog,{}, {batch=true})
         assert(n==2 and id==144 and m.offset_x==-1 and m.width==17)
         assert(es[1].direction==8 and m.inputs[1].x==6,'Original feed positions must remain fixed')
         local long=0;local cells={}
         for _,e in ipairs(es)do local k=e.position.x..','..e.position.y;assert(not cells[k],'Loop introduced duplicate cells');cells[k]=e
          if e.name=='long-handed-inserter'then long=long+1;assert(e.position.y==26.5)end
         end
         assert(long==2 and not cells['1.5,26.5'] and not cells['13.5,26.5'])
         assert(cells['-0.5,5.5'].direction==4 and cells['15.5,5.5'].direction==12)
         local a,b=fixture(16);b.power_gap=1
         local function add(name,x,y,d)a[#a+1]={name=name,entity_number=#a+1,position={x=x+.5,y=y+.5},direction=d}end
         for row=0,6 do local y=6+row*3+(row%2==0 and 2 or 0);add('arm',9,y,4);add('belt',8,y,12)end
         local rr={ingredients=r.ingredients,products={{name='science',count=1}},base_time=1,factory=r.factory}
         local next_id,changed=loops.apply(a,1,b,rr,14,{transfer_mode='auto',belt_in='belt',belt_out='belt'},100,catalog,{}, {batch=true})
         assert(changed==2 and b.width==18)
         local outputs=0
         for _,e in ipairs(a)do
          assert(e.position.x~=8.5 or e.name~='belt','Temporary output bridges must leave the pole column free')
          if e.position.x==9.5 then assert(e.name=='long-handed-inserter' and e.direction==4);outputs=outputs+1 end
         end
         assert(outputs==7,'All right-bank outputs must still reach the central product belt')
         for _,bad in ipairs({'manual','unavailable','unrelated','quality','odd'})do
          local a,b=fixture();local o={transfer_mode=bad=='manual' and 'multiple' or 'auto',belt_in='belt',transport_quality=bad=='quality' and 'rare' or 'normal'}
          local c=bad=='unavailable' and {available={}}or catalog
          local next_id,changed=loops.apply(a,1,b,r,bad=='odd' and 13 or 14,o,100,c,{},bad=='unrelated' and {}or {batch=true})
          assert(next_id==100 and changed==0 and #a==8 and b.width==15,'Ineligible bank mutated: '..bad)
         end
        """)

    def test_timeout_never_counts_as_pass(self):
        with patch.object(release, "DATA", self.root / "private"), patch.object(release, "PRIVATE", self.root / "no-config"):
            r = release.Runner(root=self.root)
            r.deadline = 0
            with self.assertRaises(release.ReleaseError):
                r.remaining()
            self.assertNotIn("complete", r.state)

    def test_edit_during_release_stops_snapshot(self):
        with patch.object(release, "DATA", self.root / "private"), patch.object(release, "PRIVATE", self.root / "no-config"):
            r = release.Runner(root=self.root)
            (self.root / "control.lua").write_text("return 100")
            with self.assertRaises(release.ReleaseError):
                r.assert_snapshot()

    def test_repeated_install_preserves_files_and_rejects_pin(self):
        mods = self.root / "mods"
        mods.mkdir()
        listing = {"mods": [{"name": release.MOD, "enabled": True}]}
        (mods / "mod-list.json").write_text(json.dumps(listing))
        with patch.object(release, "DATA", self.root / "private"), patch.object(release, "PRIVATE", self.root / "no-config"):
            r = release.Runner(root=self.root)
            r.config = {"mods": str(mods)}
            r.archive = release.package(self.root / "out", self.values, "1.0.0")
            r.install()
            target = mods / r.archive.name
            stamp = target.stat().st_mtime_ns
            r.install()
            self.assertEqual(stamp, target.stat().st_mtime_ns)
            listing["mods"][0]["version"] = "0.1.0"
            (mods / "mod-list.json").write_text(json.dumps(listing))
            with self.assertRaises(release.ReleaseError):
                r.install()

    def test_failed_publication_never_claims_complete(self):
        with patch.object(release, "DATA", self.root / "private"), patch.object(release, "PRIVATE", self.root / "no-config"), patch.dict(sys.modules, {"secrets_store": unittest.mock.Mock(read_secret=lambda _: "dummy")}), patch.object(release.Runner, "api", side_effect=release.ReleaseError("API unavailable")):
            r = release.Runner(root=self.root)
            with self.assertRaises(release.ReleaseError):
                r.publish()
            self.assertNotIn("complete", r.state)

    def test_native_failure_never_enters_cache(self):
        with patch.object(release, "DATA", self.root / "private"), patch.object(release, "PRIVATE", self.root / "no-config"):
            r = release.Runner(root=self.root)
            r.config = {"output": str(self.root / "out")}
            with self.assertRaises(release.ReleaseError):
                r.check(native=True)
            self.assertFalse(any(load.get("native") for load in (json.loads(p.read_text()) for p in (self.root / "private/cache").glob("*.json"))))

    def test_api_refuses_credential_redirect_destination(self):
        with patch.object(release, "DATA", self.root / "private"), patch.object(release, "PRIVATE", self.root / "no-config"):
            r = release.Runner(root=self.root)
            for url in ("http://api.github.com/foo", "https://evil.invalid/token", "https://api.github.com.evil.invalid/foo"):
                with self.assertRaises(release.ReleaseError):
                    r.api("POST", url, "dummy-not-a-real-token")


class ExportRetryTests(unittest.TestCase):
    def test_only_retry_changed_export(self):
        from lupa.lua52 import LuaRuntime

        source = (release.ROOT / 'control.lua').read_text(encoding='utf8')
        start = source.index('local function consumer_ready(')
        end = source.index('local phase_state=', start)
        lua = LuaRuntime()
        lua.execute("local route_deep_search=true\n" + source[start:end] + """
            local group={producer={product_out={}},connections=1}
            local c={block={is_external_output=true},failed_producer_version=1,
                     failed_receiver_version=1,failed_deep_search=true}
            local paths={[c]={{x=1}}}
            assert(not consumer_ready(group,c,paths,8))
            paths[c][2]={x=2}
            assert(consumer_ready(group,c,paths,8))
            c.connected=true
            assert(not consumer_ready(group,c,paths,8))
            c.connected=false
            c.block.is_external_output=false
            assert(not consumer_ready(group,c,paths,8))
        """)


class RecipeInputTests(unittest.TestCase):
    def test_inactive_alternatives(self):
        from lupa.lua52 import LuaRuntime

        lua = LuaRuntime()
        work = lua.execute((TOOLS.parent / "generation_work.lua").read_text(encoding="utf-8"))
        lua.eval("""function(work)
            local idle={name="seed",count=0,factory={count=0}}
            local active={name="seed",count=0.02,factory={count=0.01}}
            local rows=work.recipe_inputs({idle,active,idle,{name="missing"},{count=0,factory={count=1}}})
            assert(#rows==3 and rows[1].count==0.02 and rows[2].name=="missing" and rows[3].factory.count==1)
            assert(#work.recipe_inputs({idle})==0)
        end""")(work)


class ExportSpacingTests(unittest.TestCase):
    def test_belt_approaches(self):
        from lupa.lua52 import LuaRuntime

        lua = LuaRuntime()
        layout = lua.execute((TOOLS.parent / "export_layout.lua").read_text(encoding="utf-8"))
        clearance = lua.eval("""function(layout, n, pattern)
            local banks, samples = {}, {}
            for i=1,n do
                banks[i]={name=i,n=1}
                if pattern ~= "unknown" then
                    local row = pattern == "shared" and 0 or (i-1)*3
                    samples[i]={{y=row,weight=1}}
                    if pattern == "secondary" then
                        samples[i][2]={y=0,weight=0.01}
                    end
                end
            end
            return layout.belt_clearance(banks,samples,0)
        end""")
        self.assertEqual(clearance(layout, 40, "aligned"), 4)
        self.assertEqual(clearance(layout, 40, "shared"), 42)
        self.assertEqual(clearance(layout, 6, "unknown"), 8)
        self.assertEqual(clearance(layout, 6, "secondary"), 8)
        self.assertEqual(clearance(layout, 1, "aligned"), 4)


if __name__ == "__main__":
    unittest.main()
