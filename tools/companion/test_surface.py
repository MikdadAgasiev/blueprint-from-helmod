from lupa.luajit21 import LuaRuntime
from pathlib import Path
lua=LuaRuntime()
lua.execute('function worker_surface'+Path('tools/companion/shim.lua').read_text().split('function worker_surface')[1])
lua.execute("""
prototypes={entity={
 belt={type='transport-belt',belt_speed=1,tile_width=1,tile_height=1},
 ug={type='underground-belt',belt_speed=1,tile_width=1,tile_height=1,max_underground_distance=5},
 machine={type='assembling-machine',tile_width=3,tile_height=3}
}}
local function run(extra,protected)
 local list={
 {position={x=-.5,y=.5},name='belt',direction=4},
 {position={x=.5,y=.5},name='ug',direction=4,type='input',quality='rare'},
 {position={x=4.5,y=.5},name='ug',direction=4,type='output',quality='rare'},extra}
 local en=worker_surface(list,protected or {},10,function()return 'ug' end)
 if en==10 then assert(list[2].type=='input' and list[3].type=='output');return false end
 assert(en==13 and list[2].name=='belt' and not list[3].type and list[#list].quality=='rare' and list[#list].entity_number==12)
 return true
end
assert(run())
assert(not run({position={x=2.5,y=1.5},name='machine'}))
assert(not run({position={x=2.5,y=1.5},name='belt',direction=0}))
assert(not run(nil,{{route_bounds={left=2,right=2,top=0,bottom=0}}}))
prototypes.entity.ug.belt_speed=2
assert(not run())
""")
