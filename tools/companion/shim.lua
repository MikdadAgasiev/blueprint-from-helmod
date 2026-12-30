local function noop()end
log=function(m)if m:find('candidate')then print(m);io.flush()end end
defines={direction={north=0,east=4,south=8,west=12},events={},inventory={chest=1},wire_connector_id=d.wire,control_behavior=d.behavior}
storage={}
script={active_mods=d.mods,on_event=noop,on_init=noop,on_configuration_changed=noop}
remote={interfaces={}}
commands={add_command=noop}
helpers={write_file=noop}
prototypes=d
require('surface_compat').context=function()return d.context end
d.tile={}

d.surface_property=d.properties
local f={name=d.force_name,recipes=d.recipe,inserter_stack_size_bonus=d.bonus,bulk_inserter_capacity_bonus=d.bulk,belt_stack_size_bonus=d.stack,is_quality_unlocked=function(q)return d.quality[q] and d.quality[q].unlocked end}
for k,v in pairs(d.recipe)do v.enabled=true end
for k,v in pairs(d.item)do v.get_module_effects=function(q)return v.by_quality[q or "normal"] end end
for k,v in pairs(d.entity)do
 for key in ('get_pumping_speed get_supply_area_distance get_max_wire_distance get_max_circuit_wire_distance get_crafting_speed get_inserter_extension_speed get_inserter_rotation_speed'):gmatch('%S+')do v[key]=function(q)return v.by_quality[q or "normal"][key]end end
 v.get_inventory_size=function(i,q)return v.by_quality[q or "normal"].inventory["i"..i]end
end
d.get_entity_filtered=function(filters)local r={}for k,v in pairs(d.entity)do for _,q in ipairs(filters)do if v.type==q.type then r[k]=v end end end return r end
local s={index=d.context.index,name=d.context.name,valid=true,get_property=function(n)return d.properties[n] end}
player={index=1,force=f,surface=s,valid=true,print=noop}
game={tick=0,forces={[f.name]=f},surfaces={[s.index]=s},get_surface=function()return s end,get_player=function()return player end,print=noop}
defines.inventory=d.inventory
settings=d.game_settings
jit.opt.start('maxtrace=12000','maxmcode=32768','maxrecord=12000','maxsnap=2000','hotloop=30')
collectgarbage('setpause',170)
-- Slide whole rotated footprints before routing. Port and wire checks run afterwards.
function worker_pack(blocks,shifts,edge_only)
 local boxes={}
 for i,b in ipairs(blocks) do
  local s=shifts[i]
  local w,h=b.layout_width,b.layout_height
  if (s.turn or 0)%2==1 then w,h=h,w end
  boxes[i]={x=b.layout_left+s.x,y=b.layout_top+s.y,w=w,h=h,i=i}
 end
 if edge_only then
  -- Leave internal crossings untouched. Pull the outermost row/column
  -- towards the nearest overlapping footprint by at most six tiles.
  local left,top,right,bottom=math.huge,math.huge,-math.huge,-math.huge
  for _,b in ipairs(boxes) do
   left=math.min(left,b.x);top=math.min(top,b.y)
   right=math.max(right,b.x+b.w);bottom=math.max(bottom,b.y+b.h)
  end
  local axis,cross,size,span,edge='y','x','h','w',bottom
  if right-left>bottom-top then axis,cross,size,span,edge='x','y','w','h',right end
  for _,b in ipairs(boxes) do
   if b[axis]+b[size]==edge then
    local target=nil
    for _,a in ipairs(boxes) do
     if a[axis]+a[size]<=b[axis] and b[cross]<a[cross]+a[span] and a[cross]<b[cross]+b[span] then
      target=math.max(target or -math.huge,a[axis]+a[size]+6)
     end
    end
    if target then
     local shift=shifts[b.i]
     shift[axis]=shift[axis]+math.min(0,math.max(-6,target-b[axis]))
    end
   end
  end
  return
 end
 local function slide(axis,cross,size,span)
  table.sort(boxes,function(a,b)
   if a[axis]==b[axis] then return a.i<b.i end
   return a[axis]<b[axis]
  end)
  local edge=boxes[1][axis]
  for i,b in ipairs(boxes) do
   local target=edge
   for j=1,i-1 do
    local a=boxes[j]
    if b[cross]<a[cross]+a[span] and a[cross]<b[cross]+b[span] then
     target=math.max(target,a[axis]+a[size])
    end
   end
   local delta=math.min(0,target-b[axis])
   b[axis]=b[axis]+delta
   shifts[b.i][axis]=shifts[b.i][axis]+delta
  end
 end
 if #boxes>1 then slide('x','y','w','h');slide('y','x','h','w') end
end

-- Move one recipe family at a time; shifting unrelated groups simultaneously
-- can close the same routing channel from both ends. Score both port directions.
function worker_near(entities,blocks,translate)
 local right,bottom=-math.huge,-math.huge
 local peers,sources={},{}
 for _,b in ipairs(blocks) do
  if not b.route_bounds then return end
  right=math.max(right,b.route_bounds.right);bottom=math.max(bottom,b.route_bounds.bottom)
  for _,p in ipairs(b.output_ports or {}) do if p.flow_edge then sources[p.flow_edge]=p end end
  for _,p in ipairs(b.inputs or {}) do if p.flow_edge then peers[p.flow_edge]=p end end
 end
 local moved={}
 local names={}
 -- Each pass extends the previous placement. A shorter prefix therefore
 -- reproduces the same offsets even if recipe blocks are interleaved.
 for pass=1,(worker_group_limit or 1) do
  local family
  for _,b in ipairs(blocks) do
   local dx,dy,gain=0,0,0
   local r=b.route_bounds
   if b.recipe_node and b.recipe_node.name and not moved[b.recipe_node.name] and (not family or family==b.recipe_node.name) and not b.routing_group and b.route_machine_bounds and #(b.fluid_inputs or {})==0 and #(b.fluid_outputs or {})==0 then
    local links={}
    local function link(p,group)
     local q=group[p.flow_edge]
     if q and q~=p then links[#links+1]={q.x-p.x,q.y-p.y} end
    end
    for _,p in ipairs(b.inputs or {}) do link(p,sources) end
    for _,p in ipairs(b.output_ports or {}) do link(p,peers) end
    local function try(x,y)
     local g=0
     for _,v in ipairs(links) do g=g+math.abs(v[1])+math.abs(v[2])-math.abs(v[1]-x)-math.abs(v[2]-y) end
     if g<=gain or r.left+x<0 or r.top+y<0 or r.right+x>right or r.bottom+y>bottom then return end
     for _,a in ipairs(blocks) do if a~=b then
      local v=a.route_bounds
      if r.left+x<=v.right+6 and r.right+x>=v.left-6 and r.top+y<=v.bottom+6 and r.bottom+y>=v.top-6 then return end
     end end
     dx,dy,gain=x,y,g
    end
    for k=6,1,-1 do try(k,0);try(-k,0);try(0,k);try(0,-k) end
   end
   if gain>0 then
    family=b.recipe_node.name
    translate(b,dx,dy)
    r.left,r.right,r.top,r.bottom=r.left+dx,r.right+dx,r.top+dy,r.bottom+dy
    local m=b.route_machine_bounds
    m.left,m.right,m.top,m.bottom=m.left+dx,m.right+dx,m.top+dy,m.bottom+dy
    for j=b.entity_first,b.entity_last do
     local p=entities[j].position
     p.x,p.y=p.x+dx,p.y+dy
    end
   end
  end
  if not family then break end
  moved[family]=true
  names[#names+1]=family
 end
 return table.concat(names,',')
end
-- Only open tunnels in free routing space, before connectivity validation.
function worker_surface(list,blocks,en,underground)
 local grid,belts,protected={},{},{}
 local dirs={[0]={0,-1},[4]={1,0},[8]={0,1},[12]={-1,0}}
 local function put(x,y,e)
  grid[x]=grid[x] or {};grid[x][y]=e
 end
 local function at(x,y) return grid[x] and grid[x][y] end
 for _,b in ipairs(blocks) do
  local r=b.route_bounds
  if r then protected[#protected+1]=r end
 end
 for _,e in ipairs(list) do
  local t=prototypes.entity[e.name]
  local w,h=t.tile_width,t.tile_height
  if (e.direction or 0)%8==4 then w,h=h,w end
  for i=0,w-1 do for j=0,h-1 do put(e.position.x-w/2+i,e.position.y-h/2+j,e) end end
  if t.type=='transport-belt' then
   local u=underground(e.name)
   if u and prototypes.entity[u] and prototypes.entity[u].belt_speed==t.belt_speed then
    if belts[u] and belts[u]~=e.name then belts[u]=true else belts[u]=e.name end
   end
  end
 end
 local function open(a,name,v)
  local x,y=a.position.x-.5,a.position.y-.5
  local dx,dy=v[1],v[2]
  for step=0,prototypes.entity[a.name].max_underground_distance or 0 do
   local px,py=x+step*dx,y+step*dy
   for sign=-1,1,2 do
    local side=at(px+sign*dy,py-sign*dx)
    if side then
     local t=prototypes.entity[side.name].type
     if t=='transport-belt' or t=='underground-belt' then
      local dir=dirs[side.direction or 0]
      if not dir or dir[1]==-sign*dy and dir[2]==sign*dx then return end
     elseif t=='splitter' or t=='loader' or t=='loader-1x1' or t=='inserter' then return end
    end
   end
   local b=at(px,py)
   if step>0 and b then
    if b.name~=a.name or b.type~='output' or b.direction~=a.direction or b.quality~=a.quality or b.tags or b.control_behavior then return end
    a.name,b.name=name,name
    a.type,b.type=nil,nil
    for i=1,step-1 do
     local p,q=x+i*dx,y+i*dy
     local e={entity_number=en,name=name,direction=a.direction,quality=a.quality,position={x=p+.5,y=q+.5}}
     en=en+1;list[#list+1]=e;put(p,q,e)
    end
    return
   end
   if step>0 then
    for _,r in ipairs(protected) do
     if px>=r.left and px<=r.right and py>=r.top and py<=r.bottom then return end
    end
   end
  end
 end
 for i=1,#list do
  local a=list[i]
  local name=belts[a.name]
  if type(name)=='string' and a.type=='input' and not a.tags and not a.control_behavior and dirs[a.direction or 0] then
   open(a,name,dirs[a.direction or 0])
  end
 end
 return en
end
