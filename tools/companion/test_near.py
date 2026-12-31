from lupa.luajit21 import LuaRuntime
from pathlib import Path
lua=LuaRuntime()
lua.execute('function worker_near'+Path('tools/companion/shim.lua').read_text().split('function worker_near')[1])
lua.execute("""
local function box(x) return {left=x,right=x+2,top=0,bottom=2} end
local function run(upstream,fluid,right)
 local ent={{position={x=21,y=1}}}
 local a={route_bounds=box(upstream),output_ports={{flow_edge=1,x=upstream,y=0}}}
 local b={route_bounds=box(20),route_machine_bounds=box(20),recipe_node={name='test'},entity_first=1,entity_last=1,inputs={{x=20,y=0,flow_edge=1}},output_ports={{x=22,y=0,flow_edge=2}},fluid_inputs=fluid}
 local c={route_bounds=box(right),inputs={{x=right,y=0,flow_edge=2}}}
 worker_near(ent,{a,b,c},require('block_boundaries').translate)
 assert(b.route_bounds.left==b.route_machine_bounds.left and b.inputs[1].x==ent[1].position.x-1)
 return b.route_bounds.left
end
assert(run(0,nil,40)==20)
assert(run(40,nil,60)==26)
assert(run(40,{{}},60)==20)
assert(run(30,nil,60)==21)
""")
lua.execute("""
local function run(limit)
 worker_group_limit=limit
 local blocks,entities={},{}
 for i,name in ipairs({'a','b','a','c','d'}) do
  local x=50*i
  local function box(z) return {left=z,right=z+2,top=0,bottom=2} end
  entities[i]={position={x=x+1,y=1}}
  blocks[#blocks+1]={route_bounds=box(x),route_machine_bounds=box(x),recipe_node={name=name},
   entity_first=i,entity_last=i,output_ports={{flow_edge=i,x=x+2,y=0}}}
  blocks[#blocks+1]={route_bounds=box(x+20),inputs={{flow_edge=i,x=x+20,y=0}}}
 end
 local names=worker_near(entities,blocks,require('block_boundaries').translate)
 local expected=({1,2,1,3,4})
 for i,e in ipairs(entities) do assert(e.position.x==50*i+1+(expected[i]<=limit and 6 or 0)) end
 return names
end
assert(run(1)=='a' and run(2)=='a,b' and run(3)=='a,b,c')
""")
