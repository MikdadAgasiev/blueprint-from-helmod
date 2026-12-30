from lupa.luajit21 import LuaRuntime

LuaRuntime().execute("""
prototypes={entity={machine={tile_width=3,tile_height=3,type='assembling-machine'},belt={belt_speed=.0625}}}
package.loaded.transfer={single_device=function()return 'arm',false end}
local planner=require('direct_solid')
local settings={transfer_mode='auto',belt_in='belt',belt_out='belt',worker_pack=true}
local c={available={arm=true},inserters={'arm'}}
local function row(name,item,product,count)
 return {name=name,base_time=1,factory={name='machine',count=count},ingredients={{name=item,count=1}},products={{name=product,count=1}}}
end
local function test(sources,targets,other)
 local a,b=row('a','raw','part',sources),row('b','part','done',targets)
 if other then b.ingredients[2]={name=other,count=1} end
 settings.worker_fan=false
 assert(not next(planner.pairs_for({a,b},settings,c)))
 settings.worker_fan=true
 local pair=planner.pairs_for({a,b},settings,c)[1]
 if sources>1 and targets>1 or sources>2 then assert(not pair);return end
 local e={}
 local en,m=planner.build_pair(pair,settings,1,7,e)
 assert(#m.machine_ids==3 and en==#e+1)
 local used={}
 for _,v in ipairs(e)do
  local h=v.recipe and 3 or 1
  for i=0,h-1 do for j=0,h-1 do
   local x,y=v.position.x-h/2+i,v.position.y-h/2+j-7
   assert(x>=0 and x<m.width and y>=0 and y<m.height)
   assert(not used[100*y+x]);used[100*y+x]=true
  end end
 end
 local sum=0
 for _,p in ipairs(m.inputs)do sum=sum+p.layout_rate end
 assert(sum==(other and 2 or 1))
 assert(not next(planner.pairs_for({a,b,row('c','part','other',1)},settings,c)))
 a.products[1].count=3
 assert(not next(planner.pairs_for({a,b},settings,c)))
end
test(1,1.2,'raw');test(1.5,1,'extra');test(2,1);test(1,2);test(1,2,'extra')
test(2,2);test(2.1,1)
""")
